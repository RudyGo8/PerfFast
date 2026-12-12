<template>
  <FaDrawer
    v-model="drawerVisible"
    :title="t('module_generator.gencode.drawerTitle', { name: info.table_name || '' })"
    size="90%"
    drawer-class="gencode-drawer"
    append-to-body
    @close="emit('close')"
  >
    <ElSteps :active="activeStep" finish-status="success" simple>
      <ElStep :title="t('module_generator.gencode.stepBasic')" />
      <ElStep :title="t('module_generator.gencode.stepColumns')" />
      <ElStep :title="t('module_generator.gencode.stepPreview')" />
    </ElSteps>

    <GenBasicStep
      v-show="activeStep === 0"
      v-model:info="info"
      :rules="rules"
      :menu-options="menuOptions"
      @clear-master-sub="emit('clear-master-sub')"
      @master-sub-blur="emit('master-sub-blur')"
    />

    <GenColumnsStep
      v-show="activeStep === 1"
      v-model:info="info"
      :dict-options="dictOptions"
      :loading="loading"
      :bulk-set="bulkSet"
    />

    <GenPreviewStep
      v-show="activeStep === 2"
      v-model:preview-scope="previewScope"
      v-model:preview-types="previewTypes"
      v-model:code="code"
      :preview-loading="previewLoading"
      :preview-type-options="previewTypeOptions"
      :filtered-tree-data="filteredTreeData"
      :cm-options="cmOptions"
      @file-click="emit('file-click', $event)"
      @copy-code="emit('copy-code')"
    />

    <template #footer>
      <ElButton type="danger" :icon="Close" @click="emit('close')">{{
        t("common.close")
      }}</ElButton>
      <ElButton v-if="activeStep !== 0" type="success" :icon="Back" @click="emit('prev-step')">
        {{ t("common.prevLabel") }}
      </ElButton>
      <ElButton
        v-if="activeStep !== 2"
        type="primary"
        :loading="nextStepLoading"
        @click="emit('next-step')"
      >
        {{ nextStepButtonLabel }}
        <ElIcon class="el-icon--right"><Right /></ElIcon>
      </ElButton>
      <FaInfoTip
        v-if="activeStep === 2"
        :content="t('module_generator.gencode.downloadTip')"
        placement="top"
      >
        <ElButton type="warning" :icon="Download" :loading="loading" @click="emit('gen-download')">
          {{ t("module_generator.gencode.downloadCode") }}
        </ElButton>
      </FaInfoTip>
      <FaInfoTip
        v-if="activeStep === 2"
        :content="t('module_generator.gencode.writeLocalTip')"
        placement="top"
      >
        <ElButton type="primary" :icon="FolderOpened" :loading="loading" @click="emit('gen-write')">
          {{ t("module_generator.gencode.writeLocal") }}
        </ElButton>
      </FaInfoTip>
    </template>
  </FaDrawer>
</template>

<script setup lang="ts">
import type { FormRules } from "element-plus";
import { Close, Right, FolderOpened, Back, Download } from "@element-plus/icons-vue";
import type { EditorConfiguration } from "codemirror";
import type { GenTableSchema } from "@/api/module_generator/gencode";
import type { DictTable } from "@/api/module_system/dict";
import type { TreeNode } from "../types";
import GenBasicStep from "./FaGenBasicStep.vue";
import GenColumnsStep from "./FaGenColumnsStep.vue";
import GenPreviewStep from "./FaGenPreviewStep.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";

const { t } = useI18n();

defineOptions({ name: "GenCodeDrawer" });

const info = defineModel<GenTableSchema>("info", { required: true });

const props = defineProps<{
  rules: FormRules;
  activeStep: number;
  menuOptions: OptionType[];
  dictOptions: DictTable[];
  loading: boolean;
  nextStepLoading: boolean;
  previewLoading: boolean;
  previewTypeOptions: string[];
  filteredTreeData: TreeNode[];
  cmOptions: EditorConfiguration;
  bulkSet: (field: string | string[], value: unknown) => void;
}>();

const nextStepButtonLabel = computed(() =>
  props.activeStep === 0
    ? t("module_generator.gencode.nextColumns")
    : t("module_generator.gencode.nextPreview")
);

const drawerVisible = defineModel<boolean>({ required: true });

const previewScope = defineModel<"all" | "frontend" | "backend">("previewScope", {
  required: true,
});
const previewTypes = defineModel<string[]>("previewTypes", { required: true });
const code = defineModel<string>("code", { required: true });

interface Emits {
  close: [];
  "prev-step": [];
  "next-step": [];
  "gen-download": [];
  "gen-write": [];
  "clear-master-sub": [];
  "master-sub-blur": [];
  "file-click": [data: TreeNode];
  "copy-code": [];
}

const emit = defineEmits<Emits>();
</script>
