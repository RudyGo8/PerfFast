<template>
  <div class="crud-import-modal-host">
    <!-- 导入弹窗 -->
    <FaDialog
      v-model="importModalVisible"
      :title="dialogTitle"
      :width="props.width"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      @close="handleClose"
    >
      <!-- 滚动 -->
      <ElScrollbar :max-height="props.maxHeight">
        <!-- 表单 -->
        <ElForm
          ref="importFormRef"
          :style="'padding-right: var(--el-dialog-padding-primary)'"
          :model="importFormData"
          :rules="importFormRules"
        >
          <ElFormItem prop="files">
            <ElUpload
              ref="uploadRef"
              v-model:file-list="importFormData.files"
              class="w-full"
              :accept="props.accept"
              :drag="true"
              :limit="props.limit"
              :auto-upload="false"
              :on-exceed="handleFileExceed"
            >
              <ElIcon class="el-icon--upload"><UploadFilled /></ElIcon>
              <div class="el-upload__text">
                {{ props.dropText || t("shared.modal.dropText") }}
                <em>{{ props.browseText || t("shared.modal.browseText") }}</em>
              </div>
              <template #tip>
                <div class="el-upload__tip flex flex-wrap gap-2">
                  <ElText v-if="noteText" type="warning" class="mx-1">{{ noteText }}</ElText>
                  <ElText v-if="fileTypeWarningText" type="danger" class="mx-1">
                    {{ fileTypeWarningText }}
                  </ElText>
                  <ElLink
                    v-if="props.showTemplateDownload"
                    v-hasPerm="[`${props.contentConfig.permPrefix}:download`]"
                    class="mx-1 inline-flex items-center gap-0.5"
                    type="primary"
                    underline="never"
                    @click="handleDownloadTemplate"
                  >
                    <ElIcon class="text-base"><Download /></ElIcon>
                    <span>{{
                      props.templateDownloadText || t("shared.modal.downloadTemplate")
                    }}</span>
                  </ElLink>
                </div>
              </template>
            </ElUpload>
          </ElFormItem>
        </ElForm>
      </ElScrollbar>
      <template #footer>
        <div :style="'padding-right: var(--el-dialog-padding-primary)'">
          <ElButton @click="handleClose">{{
            props.cancelButtonText || t("shared.modal.cancel")
          }}</ElButton>
          <ElButton
            type="primary"
            :disabled="importFormData.files.length === 0 || props.loading"
            :loading="props.loading"
            @click="handleUpload"
          >
            {{ props.confirmButtonText || t("shared.modal.confirm") }}
          </ElButton>
        </div>
      </template>
    </FaDialog>
  </div>
</template>

<script lang="ts" setup>
import { Download, UploadFilled } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import type { UploadUserFile } from "element-plus";
import { ref, reactive } from "vue";
import type { IContentConfig, IObject } from "@/components/modal/types";

defineOptions({ name: "FaImportDialog", inheritAttrs: false });

/**
 * 导入模态框组件属性定义
 */
interface Props {
  /**
   * 弹窗标题
   */
  title?: string;

  /**
   * 弹窗宽度
   */
  width?: string;

  /**
   * 最大高度
   */
  maxHeight?: string;

  /**
   * 接受的文件类型
   */
  accept?: string;

  /**
   * 文件数量限制
   */
  limit?: number;

  /**
   * 是否显示下载模板按钮
   */
  showTemplateDownload?: boolean;

  /**
   * 拖放提示文本
   */
  dropText?: string;

  /**
   * 浏览按钮文本
   */
  browseText?: string;

  /**
   * 模板下载按钮文本
   */
  templateDownloadText?: string;

  /**
   * 当接口无 Content-Disposition 时使用的默认模板文件名
   */
  defaultTemplateFileName?: string;

  /**
   * 取消按钮文本
   */
  cancelButtonText?: string;

  /**
   * 确认按钮文本
   */
  confirmButtonText?: string;

  /**
   * 注意事项文本
   */
  note?: string;

  /**
   * 文件类型警告文本
   */
  fileTypeWarning?: string;

  /**
   * 上传文件的参数名
   */
  uploadFileName?: string;

  /**
   * 上传请求的额外参数
   */
  uploadData?: IObject;

  /**
   * 导入配置
   */
  contentConfig: IContentConfig;

  /**
   * 上传loading状态
   */
  loading?: boolean;
}

const { t } = useI18n();

// 定义props
const props = withDefaults(defineProps<Props>(), {
  width: "600px",
  maxHeight: "60vh",
  accept:
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet, application/vnd.ms-excel",
  limit: 1,
  showTemplateDownload: true,
  uploadFileName: "file",
  uploadData: () => ({}),
});

// 文案默认值不能写进 withDefaults：默认值会被提升到 setup() 之外，引用 t 会编译报错
const dialogTitle = computed(() => props.title ?? t("shared.modal.importTitle"));
const noteText = computed(() => props.note ?? t("shared.modal.note"));
const fileTypeWarningText = computed(
  () => props.fileTypeWarning ?? t("shared.modal.fileTypeWarning")
);

// 定义模型值（控制弹窗显示/隐藏）
const importModalVisible = defineModel<boolean>("modelValue", {
  required: true,
  default: false,
});

interface Emits {
  /** 导入成功事件 */
  "import-success": [data: any];
  /** 导入失败事件 */
  "import-fail": [error: any];
  /** 关闭事件 */
  close: [];
  /** 下载模板事件 */
  "download-template": [];
  /** 上传事件 */
  upload: [formData: FormData, file: File];
}

// 定义事件
const emit = defineEmits<Emits>();

// 引用
const importFormRef = ref(null);
const uploadRef = ref(null);

// 表单数据
const importFormData = reactive<{
  files: UploadUserFile[];
}>({
  files: [],
});

// 表单规则
const importFormRules = {
  files: [{ required: true, message: t("shared.modal.msg.fileRequired"), trigger: "blur" }],
};

// 文件超出个数限制
const handleFileExceed = () => {
  ElMessage.warning(t("shared.modal.msg.fileLimit", { limit: props.limit }));
};

// 浏览器保存文件
function saveXlsx(fileData: any, fileName: string) {
  const fileType =
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;charset=utf-8";

  const blob = new Blob([fileData], { type: fileType });
  const downloadUrl = window.URL.createObjectURL(blob);

  const downloadLink = document.createElement("a");
  downloadLink.href = downloadUrl;
  downloadLink.download = fileName;

  document.body.appendChild(downloadLink);
  downloadLink.click();

  document.body.removeChild(downloadLink);
  window.URL.revokeObjectURL(downloadUrl);
}

// 下载导入模板
async function handleDownloadTemplate() {
  try {
    const importTemplate = props.contentConfig.importTemplate;
    if (typeof importTemplate === "string") {
      window.open(importTemplate);
    } else if (typeof importTemplate === "function") {
      const response = await importTemplate();
      const fileData = response.data;
      const cd = response.headers?.["content-disposition"] as string | undefined;
      let fileName = props.defaultTemplateFileName || "template.xlsx";
      if (cd) {
        try {
          const part = cd.split(";").find((s) => s.trim().startsWith("filename"));
          if (part) {
            const raw = part.split("=")[1]?.replace(/^"|"$/g, "");
            if (raw) fileName = decodeURI(raw);
          }
        } catch {
          /* 使用 defaultTemplateFileName */
        }
      }
      saveXlsx(fileData, fileName);
    } else {
      ElMessage.error(t("shared.modal.msg.templateNotConfigured"));
    }
  } catch (error) {
    console.error("下载模板失败:", error);
    ElMessage.error(t("shared.modal.msg.downloadTemplateFailed"));
  }
}

// 上传文件 - 由父组件实现具体逻辑
const handleUpload = async () => {
  if (!importFormData.files.length) {
    ElMessage.warning(t("shared.modal.msg.selectFile"));
    return;
  }

  try {
    const file = importFormData.files[0]!.raw as File;
    const formData = new FormData();
    formData.append(props.uploadFileName, file);

    Object.keys(props.uploadData).forEach((key) => {
      formData.append(key, props.uploadData[key]);
    });

    emit("upload", formData, file);
  } catch (error: any) {
    console.error("上传失败:", error);
    ElMessage.error(t("shared.modal.msg.uploadFailed") + error.message || error);
    emit("import-fail", error);
  }
};

// 关闭弹窗
const handleClose = () => {
  importFormData.files.length = 0;
  importModalVisible.value = false;
  emit("close");
};

// 提供给父组件的方法
defineExpose({
  handleClose,
});
</script>
