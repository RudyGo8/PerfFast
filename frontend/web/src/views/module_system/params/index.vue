<template>
  <div class="fa-full-height">
    <FaCard
      class="flex min-h-0 flex-1 flex-col overflow-hidden"
      :title="t('module_system.params.pageTitle')"
    >
      <ElTabs v-model="activeTab" tabPosition="left" class="h-full">
        <!-- 品牌标识 -->
        <ElTabPane :label="t('module_system.params.tab.brand')" name="brand">
          <ParamTabPane
            :title="t('module_system.params.tab.brand')"
            :modified="brandModified"
            @save-group="saveGroup(fieldsMap.brand)"
          >
            <ParamFieldCard
              v-for="field in fieldsMap.brand"
              :key="field.key"
              :label="field.label"
              :modified="field.modified"
              @save="saveField(field)"
            >
              <FaUpload
                v-model="field.localValue"
                :style="{ width: '160px', height: '160px' }"
                :show-tip="false"
                :max-file-size="5"
                enable-crop
                @update:model-value="onFieldChange(field)"
              />
            </ParamFieldCard>
          </ParamTabPane>
        </ElTabPane>

        <!-- 网站信息 -->
        <ElTabPane :label="t('module_system.params.tab.website')" name="website">
          <ParamTabPane
            :title="t('module_system.params.tab.website')"
            :modified="websiteModified"
            @save-group="saveGroup(fieldsMap.website)"
          >
            <ParamFieldCard
              v-for="field in fieldsMap.website"
              :key="field.key"
              :label="field.label"
              :modified="field.modified"
              @save="saveField(field)"
            >
              <ElInput
                v-model="field.localValue"
                :placeholder="t('module_system.params.inputPlaceholder', { name: field.label })"
                clearable
                @input="onFieldChange(field)"
              />
            </ParamFieldCard>
          </ParamTabPane>
        </ElTabPane>

        <!-- 外部链接 -->
        <ElTabPane :label="t('module_system.params.tab.security')" name="security">
          <ParamTabPane
            :title="t('module_system.params.tab.security')"
            :modified="securityModified"
            @save-group="saveGroup(fieldsMap.security)"
          >
            <ParamFieldCard
              v-for="field in fieldsMap.security"
              :key="field.key"
              :label="field.label"
              :modified="field.modified"
              @save="saveField(field)"
            >
              <ElInput
                v-model="field.localValue"
                :placeholder="t('module_system.params.inputPlaceholder', { name: field.label })"
                clearable
                @input="onFieldChange(field)"
              />
            </ParamFieldCard>
          </ParamTabPane>
        </ElTabPane>

        <!-- 安全访问 -->
        <ElTabPane :label="t('module_system.params.tab.access')" name="access">
          <ParamTabPane
            :title="t('module_system.params.tab.access')"
            :modified="accessModified"
            @save-group="saveGroup(fieldsMap.access)"
          >
            <template v-if="fieldsMap.access.length > 0">
              <!-- IP 归属地查询 -->
              <ParamFieldCard
                :label="fieldsMap.access[0]!.label"
                :modified="fieldsMap.access[0]!.modified"
                @save="saveField(fieldsMap.access[0]!)"
              >
                <div class="flex items-center gap-3">
                  <ElSwitch
                    :model-value="fieldsMap.access[0]!.localValue === 'on'"
                    :active-text="t('module_system.params.switch.on')"
                    :inactive-text="t('module_system.params.switch.off')"
                    @change="(val: string | number | boolean) => onLocationChange(val === true)"
                  />
                  <span class="text-xs text-(--el-text-color-secondary)">
                    {{
                      fieldsMap.access[0]!.localValue === "on"
                        ? t("module_system.params.hint.locationOn")
                        : t("module_system.params.hint.locationOff")
                    }}
                  </span>
                </div>
              </ParamFieldCard>

              <!-- IP 黑名单 -->
              <ParamFieldCard
                :label="fieldsMap.access[1]!.label"
                :modified="fieldsMap.access[1]!.modified"
                @save="saveField(fieldsMap.access[1]!)"
              >
                <div class="flex flex-wrap gap-2 mb-2">
                  <ElTag
                    v-for="(ip, idx) in fieldsMap.access[1]!.ipList"
                    :key="idx"
                    type="danger"
                    closable
                    :disable-transitions="false"
                    @close="removeIp(fieldsMap.access[1]!, idx)"
                  >
                    {{ ip }}
                  </ElTag>
                  <span
                    v-if="fieldsMap.access[1]!.ipList.length === 0"
                    class="text-xs text-(--el-text-color-placeholder) leading-8"
                    >{{ t("module_system.params.ip.empty") }}</span
                  >
                </div>
                <div class="flex gap-2">
                  <ElInput
                    v-model="fieldsMap.access[1]!.newIp"
                    :placeholder="t('module_system.params.ip.placeholder')"
                    size="small"
                    class="w-48!"
                    @keyup.enter="addIp(fieldsMap.access[1]!)"
                  />
                  <ElButton
                    size="small"
                    type="primary"
                    :disabled="!fieldsMap.access[1]!.newIp.trim()"
                    @click="addIp(fieldsMap.access[1]!)"
                    >{{ t("common.add") }}</ElButton
                  >
                </div>
              </ParamFieldCard>
            </template>
          </ParamTabPane>
        </ElTabPane>

        <!-- 演示环境 -->
        <ElTabPane :label="t('module_system.params.tab.demo')" name="demo">
          <ParamTabPane
            :title="t('module_system.params.tab.demo')"
            :modified="demoModified"
            @save-group="saveGroup(fieldsMap.demo)"
          >
            <template v-if="fieldsMap.demo.length > 0">
              <!-- 演示模式 -->
              <ParamFieldCard
                :label="fieldsMap.demo[0]!.label"
                :modified="fieldsMap.demo[0]!.modified"
                @save="saveField(fieldsMap.demo[0]!)"
              >
                <div class="flex items-center gap-3">
                  <ElSwitch
                    :model-value="fieldsMap.demo[0]!.localValue === 'on'"
                    :active-text="t('module_system.params.switch.on')"
                    :inactive-text="t('module_system.params.switch.off')"
                    @change="(val: string | number | boolean) => onDemoChange(val === true)"
                  />
                  <span class="text-xs text-(--el-text-color-secondary)">
                    {{
                      fieldsMap.demo[0]!.localValue === "on"
                        ? t("module_system.params.hint.demoOn")
                        : t("module_system.params.hint.demoOff")
                    }}
                  </span>
                </div>
              </ParamFieldCard>

              <!-- IP 白名单 -->
              <ParamFieldCard
                :label="fieldsMap.demo[1]!.label"
                :modified="fieldsMap.demo[1]!.modified"
                @save="saveField(fieldsMap.demo[1]!)"
              >
                <div class="flex flex-wrap gap-2 mb-2">
                  <ElTag
                    v-for="(ip, idx) in fieldsMap.demo[1]!.ipList"
                    :key="idx"
                    type="success"
                    closable
                    :disable-transitions="false"
                    @close="removeIp(fieldsMap.demo[1]!, idx)"
                  >
                    {{ ip }}
                  </ElTag>
                  <span
                    v-if="fieldsMap.demo[1]!.ipList.length === 0"
                    class="text-xs text-(--el-text-color-placeholder) leading-8"
                    >{{ t("module_system.params.ip.empty") }}</span
                  >
                </div>
                <div class="flex gap-2">
                  <ElInput
                    v-model="fieldsMap.demo[1]!.newIp"
                    :placeholder="t('module_system.params.ip.placeholder')"
                    size="small"
                    class="w-48!"
                    @keyup.enter="addIp(fieldsMap.demo[1]!)"
                  />
                  <ElButton
                    size="small"
                    type="primary"
                    :disabled="!fieldsMap.demo[1]!.newIp.trim()"
                    @click="addIp(fieldsMap.demo[1]!)"
                    >{{ t("common.add") }}</ElButton
                  >
                </div>
              </ParamFieldCard>
            </template>
          </ParamTabPane>
        </ElTabPane>
      </ElTabs>
    </FaCard>
  </div>
</template>

<script setup lang="ts">
import { ElMessage } from "element-plus";
import ParamsAPI from "@/api/module_system/params";
import { useConfigStore } from "@stores";
import ParamTabPane from "./components/ParamTabPane.vue";
import ParamFieldCard from "./components/ParamFieldCard.vue";

const { t } = useI18n();

// 与菜单 route_name 一致：KeepAlive 的 include/exclude 按组件 name 匹配
defineOptions({ name: "Params" });

const configStore = useConfigStore();
const activeTab = ref("brand");

// ─── 字段类型 ───

interface ParamField {
  key: string;
  label: string;
  localValue: string;
  displayValue: string;
  id?: number;
  configName?: string;
  configKey?: string;
  ipList: string[];
  newIp: string;
  modified: boolean;
}

// ─── 工具函数 ───

function buildField(key: string, label: string): ParamField {
  const param = configStore.configData[key];
  const raw = param?.config_value ?? "";
  const display = typeof raw === "string" && raw.trim() ? raw.trim() : "";
  let ipArr: string[] = [];
  if (raw) {
    try {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) ipArr = parsed;
    } catch {
      // 不是 JSON 数组，当纯文本处理
    }
  }
  return {
    key,
    label,
    localValue: display,
    displayValue: display,
    id: param?.id,
    configName: param?.config_name,
    configKey: param?.config_key,
    ipList: ipArr,
    newIp: "",
    modified: false,
  };
}

// ─── 字段分组 ▸ 按配置项组织 ───

const fieldsMap = reactive({
  brand: [] as ParamField[],
  website: [] as ParamField[],
  security: [] as ParamField[],
  access: [] as ParamField[],
  demo: [] as ParamField[],
});

function rebuildFields() {
  fieldsMap.brand = [
    buildField("logo_url", "Logo"),
    buildField("favicon", "Favicon"),
    buildField("login_bg", t("module_system.params.field.loginBg")),
  ];
  fieldsMap.website = [
    buildField("sys_name", t("module_system.params.field.sysName")),
    buildField("login_title", t("module_system.params.field.loginTitle")),
    buildField("login_subtitle", t("module_system.params.field.loginSubtitle")),
    buildField("version", t("module_system.params.field.version")),
    buildField("copyright", t("module_system.params.field.copyright")),
    buildField("keep_record", t("module_system.params.field.recordNo")),
    buildField("help_doc", t("module_system.params.field.helpDoc")),
    buildField("git_code", t("module_system.params.field.sourceCode")),
  ];
  fieldsMap.security = [
    buildField("privacy", t("module_system.params.field.privacy")),
    buildField("clause", t("module_system.params.field.clause")),
  ];
  fieldsMap.access = [
    buildField("ip_location_enable", t("module_system.params.field.ipLocation")),
    buildField("ip_black_list", t("module_system.params.field.ipBlacklist")),
  ];
  fieldsMap.demo = [
    buildField("demo_enable", t("module_system.params.field.demoMode")),
    buildField("ip_white_list", t("module_system.params.field.ipWhitelist")),
  ];
}

// ─── 计算 ▸ 分组是否有修改 ───

const brandModified = computed(() => fieldsMap.brand.some((f) => f.modified));
const websiteModified = computed(() => fieldsMap.website.some((f) => f.modified));
const securityModified = computed(() => fieldsMap.security.some((f) => f.modified));
const accessModified = computed(() => fieldsMap.access.some((f) => f.modified));
const demoModified = computed(() => fieldsMap.demo.some((f) => f.modified));

// ─── IP 操作 ───

function addIp(field: ParamField) {
  const ip = field.newIp.trim();
  if (!ip) return;
  if (!/^(\d{1,3}\.){3}\d{1,3}$/.test(ip)) {
    ElMessage.warning(t("module_system.params.msg.invalidIp"));
    return;
  }
  if (field.ipList.includes(ip)) {
    ElMessage.info(t("module_system.params.msg.ipExists"));
    return;
  }
  field.ipList.push(ip);
  field.localValue = JSON.stringify(field.ipList);
  field.modified = true;
  field.newIp = "";
}

function removeIp(field: ParamField, index: number) {
  field.ipList.splice(index, 1);
  field.localValue = JSON.stringify(field.ipList);
  field.modified = true;
}

// ─── 保存 ───

function onFieldChange(field: ParamField) {
  field.modified = field.localValue !== field.displayValue;
}

function onDemoChange(val: boolean) {
  const field = fieldsMap.demo[0]!;
  if (!field) return;
  field.localValue = val ? "on" : "off";
  field.modified = field.localValue !== field.displayValue;
}

function onLocationChange(val: boolean) {
  const field = fieldsMap.access[0]!;
  if (!field) return;
  field.localValue = val ? "on" : "off";
  field.modified = field.localValue !== field.displayValue;
}

async function saveField(field: ParamField) {
  if (!field.id) {
    ElMessage.warning(t("module_system.params.msg.missingId", { name: field.label }));
    return;
  }
  if (!field.modified) {
    ElMessage.info(t("module_system.params.msg.noChange"));
    return;
  }
  try {
    await ParamsAPI.updateParams(field.id, {
      config_value: field.localValue,
      config_name: field.configName,
      config_key: field.configKey,
    });
    field.modified = false;
    field.displayValue = field.localValue;
    configStore.isConfigLoaded = false;
    await configStore.getConfig();
  } catch {
    // 已由全局拦截器提示
  }
}

async function saveGroup(fields: ParamField[]) {
  const modified = fields.filter((f) => f.modified && f.id);
  if (modified.length === 0) {
    ElMessage.info(t("module_system.params.msg.noUnsaved"));
    return;
  }
  let successCount = 0;
  for (const field of modified) {
    try {
      await ParamsAPI.updateParams(field.id!, {
        config_value: field.localValue,
        config_name: field.configName,
        config_key: field.configKey,
      });
      field.modified = false;
      field.displayValue = field.localValue;
      successCount++;
    } catch {
      // 已由全局拦截器提示
    }
  }
  if (successCount > 0) {
    configStore.isConfigLoaded = false;
    await configStore.getConfig();
  }
}

// ─── 初始化 ───

onMounted(async () => {
  if (!configStore.isConfigLoaded) {
    await configStore.getConfig();
  }
  rebuildFields();
});
</script>

<style scoped>
:deep(.el-tabs) {
  flex: 1;
  min-height: 0;
}

:deep(.el-tabs__content) {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
</style>
