<!-- 交付内容编辑：附件上传 + 在线文档链接。附件走统一存储接口，这里只持有引用 -->
<template>
  <div class="w-full">
    <template v-if="part !== 'links'">
      <div v-if="model.attachments?.length" class="mb-2 flex flex-col gap-1">
        <div
          v-for="(file, index) in model.attachments"
          :key="`${file.url}-${index}`"
          class="flex items-center gap-2 text-sm"
        >
          <ElIcon><Document /></ElIcon>
          <ElLink type="primary" :href="file.url" target="_blank">{{ file.name }}</ElLink>
          <ElButton
            v-if="!disabled"
            link
            type="danger"
            size="small"
            @click="model.attachments?.splice(index, 1)"
          >
            {{ t("module_perf.demand.removeAttachment") }}
          </ElButton>
        </div>
      </div>
      <ElUpload
        v-if="!disabled"
        :show-file-list="false"
        :http-request="handleUpload"
        :disabled="uploading"
      >
        <ElButton :loading="uploading" plain type="primary" size="small">
          {{ t("module_perf.demand.uploadAttachment") }}
        </ElButton>
      </ElUpload>
      <div v-if="part === 'all'" class="mt-1 text-xs text-(--el-text-color-secondary)">
        {{ t("module_perf.demand.attachmentTip") }}
      </div>
    </template>

    <div
      v-for="(link, index) in model.data_links ?? []"
      :key="index"
      class="mb-2 flex flex-wrap items-center gap-2"
      :class="{ 'mt-2': part === 'all' }"
    >
      <ElInput
        v-model="link.label"
        class="w-40"
        :disabled="disabled"
        :placeholder="t('module_perf.demand.linkLabel')"
        maxlength="200"
      />
      <ElInput
        v-model="link.url"
        class="min-w-60 flex-1"
        :disabled="disabled"
        :placeholder="t('module_perf.demand.linkUrl')"
        maxlength="1000"
      />
      <ElButton v-if="!disabled" link type="danger" @click="model.data_links?.splice(index, 1)">
        {{ t("module_perf.demand.removeLink") }}
      </ElButton>
    </div>
    <ElButton v-if="!disabled && part !== 'attachments'" link type="primary" @click="addLink">
      + {{ t("module_perf.demand.addLink") }}
    </ElButton>
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "DeliveryEditor" });

import type { AxiosResponse } from "axios";
import { Document } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import type { PerfDemandAttachment, PerfDemandDataLink } from "@/api/module_perf/demand";
import { request } from "@utils";

interface DeliveryModel {
  attachments?: PerfDemandAttachment[];
  data_links?: PerfDemandDataLink[];
}

const model = defineModel<DeliveryModel>({ required: true });

withDefaults(
  defineProps<{
    disabled?: boolean;
    /** 只编辑附件、只编辑链接，或两者都编辑 */
    part?: "all" | "attachments" | "links";
  }>(),
  { disabled: false, part: "all" }
);

const { t } = useI18n();
const uploading = ref(false);

function addLink() {
  if (!model.value.data_links) model.value.data_links = [];
  model.value.data_links.push({ label: "", url: "" });
}

async function handleUpload(options: { file: File }) {
  uploading.value = true;
  try {
    const payload = new FormData();
    payload.append("file", options.file);
    const response = await request.post<
      ApiResponse<UploadFilePath>,
      AxiosResponse<ApiResponse<UploadFilePath>>
    >("/common/file/upload", payload, {
      params: { upload_type: "file" },
      headers: { "Content-Type": "multipart/form-data" },
    });
    const uploaded = response.data.data;
    if (!uploaded?.file_url) throw new Error(t("module_perf.demand.uploadFailed"));
    if (!model.value.attachments) model.value.attachments = [];
    model.value.attachments.push({
      name: uploaded.origin_name || uploaded.file_name || options.file.name,
      url: uploaded.file_url,
      size: options.file.size,
      type: options.file.type,
    });
    ElMessage.success(t("module_perf.demand.uploadSuccess"));
  } catch {
    ElMessage.error(t("module_perf.demand.uploadFailed"));
  } finally {
    uploading.value = false;
  }
}
</script>
