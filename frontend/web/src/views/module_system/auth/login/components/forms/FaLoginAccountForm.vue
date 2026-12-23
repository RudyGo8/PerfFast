<!-- 账号密码登录表单（含验证码、滑块） -->
<template>
  <div>
    <ElForm
      ref="formRef"
      :model="loginForm"
      :rules="rules"
      :key="formKey"
      class="login-page-form"
      :validate-on-rule-change="false"
      @keyup.enter="$emit('submit')"
    >
      <ElFormItem prop="username">
        <ElInput
          class="custom-height"
          v-model.trim="loginForm.username"
          clearable
          :placeholder="$t('login.placeholder.username')"
        >
          <template #prefix>
            <ElIcon><User /></ElIcon>
          </template>
        </ElInput>
      </ElFormItem>

      <FaInfoTip :visible="isCapsLock" :content="$t('login.capsLock')" placement="right">
        <ElFormItem prop="password">
          <ElInput
            class="custom-height"
            v-model.trim="loginForm.password"
            type="password"
            autocomplete="off"
            show-password
            clearable
            :placeholder="$t('login.placeholder.password')"
            @keyup="onPasswordKeyup"
          >
            <template #prefix>
              <ElIcon><Lock /></ElIcon>
            </template>
          </ElInput>
        </ElFormItem>
      </FaInfoTip>

      <div class="login-form-tail flex flex-col gap-[1.1rem]">
        <div class="relative pb-3">
          <div
            class="relative z-2 overflow-hidden select-none rounded-lg border border-transparent transition duration-300"
            :class="{ 'border-[#FF4E4F]!': !isPassing && isClickPass }"
          >
            <FaPuzzleCaptcha
              v-if="captchaState.enable"
              ref="puzzleRef"
              :bg-image="captchaState.img_base"
              :piece-image="captchaState.piece_base"
              :piece-y="captchaState.piece_y"
              :piece-width="captchaState.piece_width"
              :piece-height="captchaState.piece_height"
              :bg-width="captchaState.bg_width"
              :bg-height="captchaState.bg_height"
              :passed="isPassing"
              :loading="codeLoading"
              :text="$t('login.puzzleText')"
              :title-text="$t('login.puzzleTitle')"
              :success-text="$t('login.sliderSuccessText')"
              :close-text="$t('common.closeAction')"
              :entry-text="$t('login.puzzleEntry')"
              @verify="(pos: number) => emit('sliderPass', pos)"
              @request="emit('requestPuzzle')"
              @refresh="emit('getCaptcha')"
            />
          </div>
          <p
            class="absolute top-0 z-1 mt-2 px-px text-xs text-[#f56c6c] transition duration-300"
            :class="{ 'opacity-0': !isClickPass, 'translate-y-10': !isPassing && isClickPass }"
          >
            {{ $t("login.placeholder.slider") }}
          </p>
        </div>

        <div class="login-options-row flex items-center justify-between text-sm">
          <ElCheckbox v-model="loginForm.remember" class="login-remember">
            {{ $t("login.rememberPwd") }}
          </ElCheckbox>
          <ElLink
            type="primary"
            underline="never"
            class="inline-flex items-center text-sm leading-[inherit]!"
            @click="$emit('forget')"
          >
            {{ $t("login.forgetPwd") }}
          </ElLink>
        </div>

        <div>
          <ElButton
            class="h-11 w-full rounded-lg! text-base font-medium"
            type="primary"
            :loading="loading"
            v-ripple
            @click="$emit('submit')"
          >
            {{ $t("login.btnText") }}
          </ElButton>
        </div>

        <ElButton
          v-if="feishuEnabled"
          class="login-secondary-btn h-11 w-full min-w-0 rounded-lg! text-base font-medium"
          plain
          @click="$emit('feishuLogin')"
        >
          <span class="inline-flex items-center gap-2">
            <svg
              class="block shrink-0"
              viewBox="0 0 48 48"
              width="20"
              height="20"
              xmlns="http://www.w3.org/2000/svg"
              aria-hidden="true"
            >
              <path
                d="M10 8c0 1 7 3.5 14.745 16.744 0 0 4.184-4.363 6.255-5.744 1.5-1 2.712-1.332 2.712-1.332C33.712 15.156 29.5 8 28 8z"
                fill="#00d6b9"
              />
              <path
                d="M43.5 18.5c-1-.667-3.65-1.771-6.5-1.5a15 15 0 0 0-3.288.668S32.5 18 31 19c-2.07 1.38-6.255 5.744-6.255 5.744-1.428 1.397-3.05 2.732-5.245 3.756 0 0 7 3 11.5 3 5.063 0 7-3.5 7-3.5 1.5-3.305 3.5-7 5.5-9.5"
                fill="#163c9a"
              />
              <path
                d="M4 17.5v17c0 1 6 5.5 15 5.5 10 0 17.05-7.705 19-12 0 0-1.937 3.5-7 3.5-4.5 0-11.5-3-11.5-3-5.117-2.239-10.03-6.577-12.906-9.117C4.974 17.953 4 17.093 4 17.5"
                fill="#3370ff"
              />
            </svg>
            <span>{{ $t("login.feishuLogin") }}</span>
          </span>
        </ElButton>
      </div>
    </ElForm>

    <FaLoginAuthLinkRow
      :hint="$t('login.noAccount')"
      :link-text="$t('login.register')"
      @link="$emit('register')"
    />
  </div>
</template>

<script setup lang="ts">
import { Lock, User } from "@element-plus/icons-vue";
import type { CaptchaInfo, LoginFormData } from "@/api/module_system/auth";
import type { FormRules } from "element-plus";

const loginForm = defineModel<LoginFormData>("loginForm", { required: true });

defineOptions({ name: "FaLoginAccountForm" });

interface Props {
  rules: FormRules;
  captchaState: CaptchaInfo;
  codeLoading: boolean;
  formKey: number | string;
  isDark: boolean;
  loading: boolean;
  /** 是否开启飞书授权登录（未开启时隐藏入口） */
  feishuEnabled: boolean;
}

withDefaults(defineProps<Props>(), { feishuEnabled: false });

const isPassing = defineModel<boolean>("isPassing", { required: true });
const isClickPass = defineModel<boolean>("isClickPass", { required: true });

interface Emits {
  submit: [];
  getCaptcha: [];
  forget: [];
  register: [];
  sliderPass: [position: number];
  requestPuzzle: [];
  feishuLogin: [];
}

const emit = defineEmits<Emits>();

const formRef = ref();
const puzzleRef = ref<{ reset?: () => void; open?: () => void } | null>(null);
const isCapsLock = ref(false);

function onPasswordKeyup(event: KeyboardEvent) {
  if (event instanceof KeyboardEvent) {
    isCapsLock.value = event.getModifierState("CapsLock");
    if (event.key === "Enter") {
      emit("submit");
    }
  }
}

defineExpose({
  validate: () => formRef.value?.validate?.(),
  clearValidate: () => formRef.value?.clearValidate?.(),
  resetDragVerify: () => puzzleRef.value?.reset?.(),
  openPuzzle: () => puzzleRef.value?.open?.(),
});
</script>
