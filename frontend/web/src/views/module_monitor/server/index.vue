<template>
  <div class="flex flex-col relative last:mb-0">
    <ElRow :gutter="16">
      <!-- CPU 使用情况 -->
      <ElCol :xs="24" :sm="12" class="mb-5">
        <FaCard>
          <template #header>
            <div class="flex items-center gap-2">
              <FaSvgIcon icon="ri:cpu-line" class="text-lg" />
              <h3>{{ t("module_monitor.server.cpuUsage") }}</h3>
            </div>
          </template>
          <div class="flex items-center flex-col gap-4">
            <div class="flex items-center gap-6 max-md:flex-col max-md:gap-3">
              <div class="w-36 shrink-0">
                <FaRingChart
                  v-bind="cpuUsage"
                  height="144px"
                  :show-legend="false"
                  :radius="['68%', '88%']"
                  :border-radius="3"
                />
              </div>
              <ElDescriptions :column="2" size="small" border>
                <ElDescriptionsItem :label="t('module_monitor.server.cpuCores')">
                  {{ server.cpu?.cpu_num || 0 }}
                </ElDescriptionsItem>
                <ElDescriptionsItem :label="t('module_monitor.server.cpuUsedCores')">
                  {{ Math.floor(((server.cpu?.used || 0) * (server.cpu?.cpu_num || 0)) / 100) }}
                </ElDescriptionsItem>
                <ElDescriptionsItem :label="t('module_monitor.server.cpuUserRate')">
                  {{ (server.cpu?.used || 0).toFixed(1) }}%
                </ElDescriptionsItem>
                <ElDescriptionsItem :label="t('module_monitor.server.cpuSysRate')">
                  {{ (server.cpu?.sys || 0).toFixed(1) }}%
                </ElDescriptionsItem>
              </ElDescriptions>
            </div>
          </div>
        </FaCard>
      </ElCol>

      <!-- 内存使用情况 -->
      <ElCol :xs="24" :sm="12" class="mb-5">
        <FaCard>
          <template #header>
            <div class="flex items-center gap-2">
              <FaSvgIcon icon="ri:ram-line" class="text-lg" />
              <h3>{{ t("module_monitor.server.memUsage") }}</h3>
            </div>
          </template>
          <div class="flex items-center flex-col gap-4">
            <div class="flex items-center gap-6 max-md:flex-col max-md:gap-3">
              <div class="w-36 shrink-0">
                <FaRingChart
                  v-bind="memUsage"
                  height="144px"
                  :show-legend="false"
                  :radius="['68%', '88%']"
                  :border-radius="3"
                />
              </div>
              <ElDescriptions :column="2" size="small" border>
                <ElDescriptionsItem :label="t('module_monitor.server.memTotal')">
                  {{ server.mem?.total }}
                </ElDescriptionsItem>
                <ElDescriptionsItem :label="t('module_monitor.server.memUsed')">
                  {{ server.mem?.used }}
                </ElDescriptionsItem>
                <ElDescriptionsItem :label="t('module_monitor.server.memFree')">
                  {{ server.mem?.free }}
                </ElDescriptionsItem>
                <ElDescriptionsItem :label="t('module_monitor.server.memPython')">
                  {{ server.py?.memory_usage ? server.py.memory_usage.toFixed(1) + "%" : "-" }}
                </ElDescriptionsItem>
              </ElDescriptions>
            </div>
          </div>
        </FaCard>
      </ElCol>
    </ElRow>

    <ElRow :gutter="16">
      <!-- 服务器基本信息 -->
      <ElCol :xs="24" :sm="12" class="mb-5">
        <FaCard>
          <template #header>
            <div class="flex items-center gap-2">
              <FaSvgIcon icon="ri:server-line" class="text-lg" />
              <h3>{{ t("module_monitor.server.sysInfo") }}</h3>
            </div>
          </template>
          <ElDescriptions :column="1" size="small" border>
            <ElDescriptionsItem :label="t('module_monitor.server.sysName')">
              {{ server.sys?.computer_name || "-" }}
            </ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_monitor.server.sysOs')">
              {{ server.sys?.os_name || "-" }}
            </ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_monitor.server.sysIp')">
              {{ server.sys?.computer_ip || "-" }}
            </ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_monitor.server.sysArch')">
              {{ server.sys?.os_arch || "-" }}
            </ElDescriptionsItem>
          </ElDescriptions>
        </FaCard>
      </ElCol>

      <!-- Python运行环境 -->
      <ElCol :xs="24" :sm="12" class="mb-5">
        <FaCard>
          <template #header>
            <div class="flex items-center gap-2">
              <FaSvgIcon icon="ri:code-s-slash-line" class="text-lg" />
              <h3>{{ t("module_monitor.server.pyEnv") }}</h3>
            </div>
          </template>
          <ElDescriptions :column="2" size="small" border>
            <ElDescriptionsItem :label="t('module_monitor.server.pyName')">
              {{ server.py?.name || "-" }}
            </ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_monitor.server.pyVersion')">
              {{ server.py?.version || "-" }}
            </ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_monitor.server.pyStartTime')">
              {{ server.py?.start_time || "-" }}
            </ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_monitor.server.pyRunTime')">
              {{ server.py?.run_time || "-" }}
            </ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_monitor.server.pyHome')" :span="2">
              {{ server.py?.home || "-" }}
            </ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_monitor.server.projectPath')" :span="2">
              {{ server.sys?.user_dir || "-" }}
            </ElDescriptionsItem>
          </ElDescriptions>
        </FaCard>
      </ElCol>
    </ElRow>

    <!-- 磁盘使用情况 -->
    <ElRow :gutter="16">
      <ElCol :span="24" class="mb-5">
        <FaCard>
          <template #header>
            <div class="flex items-center gap-2">
              <FaSvgIcon icon="ri:hard-drive-2-line" class="text-lg" />
              <h3>{{ t("module_monitor.server.diskUsage") }}</h3>
            </div>
          </template>
          <FaTable disable-row-drag empty-height="auto" height="auto" :data="server.disks" stripe>
            <template #empty>
              <ElEmpty :image-size="80" :description="t('cards.empty')" />
            </template>
            <ElTableColumn
              :label="t('module_monitor.server.diskPath')"
              prop="dir_name"
              show-overflow-tooltip
            />
            <ElTableColumn
              :label="t('module_monitor.server.diskFs')"
              prop="sys_type_name"
              align="center"
              width="100"
            />
            <ElTableColumn
              :label="t('module_monitor.server.diskName')"
              prop="type_name"
              show-overflow-tooltip
            />
            <ElTableColumn :label="t('module_monitor.server.diskRate')" align="center" width="200">
              <template #default="{ row }">
                <ElProgress
                  :percentage="Number(row.usage)"
                  :status="row.usage > 80 ? 'exception' : row.usage > 60 ? 'warning' : 'success'"
                  :stroke-width="16"
                  text-inside
                />
              </template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_monitor.server.diskTotal')"
              prop="total"
              align="right"
              width="100"
            />
            <ElTableColumn
              :label="t('module_monitor.server.diskUsed')"
              prop="used"
              align="right"
              width="100"
            />
            <ElTableColumn
              :label="t('module_monitor.server.diskFree')"
              prop="free"
              align="right"
              width="100"
            />
          </FaTable>
        </FaCard>
      </ElCol>
    </ElRow>
  </div>
</template>

<script lang="ts" setup>
import { getCssVar } from "@utils";
import ServerAPI, { type ServerInfo } from "@/api/module_monitor/server";

// 与菜单 route_name 一致：KeepAlive 的 include/exclude 按组件 name 匹配
defineOptions({ name: "MonitorServer" });

const { t } = useI18n();

const server = ref<ServerInfo>({
  cpu: { cpu_num: 0, used: 0, sys: 0, free: 0 },
  mem: { total: "", used: "", free: "", usage: 0 },
  sys: { computer_name: "", os_name: "", computer_ip: "", os_arch: "", user_dir: "" },
  py: {
    name: "",
    version: "",
    start_time: "",
    run_time: "",
    home: "",
    memory_total: "",
    memory_used: "",
    memory_free: "",
    memory_usage: 0,
  },
  disks: [],
});

function usageRing(label: string, value = 0) {
  const used = Math.min(100, Math.max(0, value));
  const tone = used > 80 ? "danger" : used > 60 ? "warning" : "success";
  return {
    centerText: used.toFixed(1) + "%",
    colors: [getCssVar("--el-color-" + tone).trim(), getCssVar("--el-fill-color").trim()],
    data: [
      { name: label, value: used },
      { name: t("module_monitor.server.diskFree"), value: Number((100 - used).toFixed(2)) },
    ],
  };
}

const cpuUsage = computed(() =>
  usageRing(t("module_monitor.server.cpuUserRate"), server.value.cpu?.used)
);
const memUsage = computed(() =>
  usageRing(t("module_monitor.server.memUsed"), server.value.mem?.usage)
);

async function fetchServerInfo() {
  try {
    const res = await ServerAPI.getServer();
    if (res.data?.data) {
      server.value = res.data.data;
    }
  } catch {
    // 静默忽略错误
  }
}

onMounted(fetchServerInfo);
</script>
