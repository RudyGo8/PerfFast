<!-- 通知组件 -->
<template>
  <div
    class="fa-notification-panel fa-card-sm shadow-xl! flex flex-col"
    :style="{
      transform: show ? 'scaleY(1)' : 'scaleY(0.9)',
      opacity: show ? 1 : 0,
    }"
    v-show="visible"
    @click.stop
  >
    <div class="flex-cb px-3.5 mt-3.5 shrink-0">
      <span class="text-base font-medium text-g-800">{{ $t("notice.title") }}</span>
    </div>

    <ElScrollbar class="flex-1 min-h-0 overflow-y-scroll scrollbar-thin">
      <ul v-if="noticeStore.approvalNotifications.length">
        <li v-for="item in noticeStore.approvalNotifications" :key="item.id">
          <button
            type="button"
            class="flex w-full items-center gap-3 px-3.5 py-3.5 text-left hover:bg-g-200/60"
            @click="openApproval(item)"
          >
            <span class="flex-cc size-9 shrink-0 rounded-lg bg-danger/12 text-danger">
              <FaSvgIcon class="text-lg" icon="ri:inbox-archive-line" />
            </span>
            <span class="min-w-0 grow">
              <span class="block text-sm text-g-900">{{ item.title }}</span>
              <span class="mt-1.5 block text-xs text-g-500">
                <template v-if="item.biz_type === 'contract_section'">
                  {{ $t("notice.sectionSubmitted", { node: item.node_name }) }}
                </template>
                <template v-else-if="item.biz_type === 'contract_evaluation'">
                  {{ $t("notice.evaluationLaunched") }}
                </template>
                <template v-else-if="item.biz_type === 'contract_sign'">
                  {{ $t("notice.partyASignTask") }}
                </template>
                <template v-else>
                  {{ $t("notice.approvalTask", { node: item.node_name }) }}
                </template>
                · {{ item.created_at }}
              </span>
            </span>
            <span class="size-2 shrink-0 rounded-full bg-danger"></span>
          </button>
        </li>
      </ul>
      <ul>
        <li
          v-for="(item, index) in noticeList"
          :key="item.title + item.time"
          class="box-border flex-c px-3.5 py-3.5 c-p last:border-b-0 hover:bg-g-200/60"
          @click="handleMarkAsRead(index)"
        >
          <div
            class="size-9 leading-9 text-center rounded-lg flex-cc"
            :class="item.type === 2 ? 'bg-warning/12 text-warning' : 'bg-theme/12 text-theme'"
          >
            <FaSvgIcon class="text-lg bg-transparent!" :icon="getNoticeIcon(item.type)" />
          </div>
          <div class="w-[calc(100%-45px)] ml-3.5">
            <h4 class="text-sm font-normal leading-5.5 text-g-900">{{ item.title }}</h4>
            <p class="mt-1.5 text-xs text-g-500">{{ item.time }}</p>
          </div>
          <div v-if="!item.read" class="ml-2 size-2 rounded-full bg-danger shrink-0"></div>
        </li>
      </ul>

      <!-- 空状态 -->
      <div
        v-show="noticeList.length === 0 && noticeStore.approvalNotifications.length === 0"
        class="h-full text-g-500 text-center bg-transparent! flex flex-col items-center justify-center mt-12"
      >
        <FaSvgIcon icon="ri:inbox-archive-line" class="text-5xl" />
        <p class="mt-3.5 text-xs bg-transparent!">{{ $t("notice.empty") }}</p>
      </div>
    </ElScrollbar>

    <div
      v-if="canManageAnnouncements || canViewApprovals"
      class="box-border flex w-full shrink-0 gap-2 px-3.5 pt-2 pb-3.5"
    >
      <ElButton
        v-if="canManageAnnouncements"
        class="flex-1"
        @click="handleViewAnnouncements"
        v-ripple
      >
        {{ $t("notice.viewAnnouncements") }}
      </ElButton>
      <ElButton v-if="canViewApprovals" class="flex-1" @click="handleViewApprovals" v-ripple>
        {{ $t("notice.viewApprovals") }}
      </ElButton>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import type { PerfApprovalNotification } from "@/api/module_perf/inbox";
import { useAuth } from "@/hooks/core/useAuth";
import { useNoticeStore } from "@/store/modules/notice.store";
import { useUserStore } from "@/store/modules/user.store";

defineOptions({ name: "FaNotification" });

const router = useRouter();
const { t } = useI18n();
const noticeStore = useNoticeStore();
const userStore = useUserStore();
const { hasAuth } = useAuth();
const canManageAnnouncements = computed(() => hasAuth("module_system:notice:query"));
const canViewApprovals = computed(() => hasAuth("module_perf:inbox:query"));

interface NoticeItem {
  id?: number;
  title: string;
  time: string;
  read: boolean;
  type: number;
}

interface Props {
  value: boolean;
}

const props = withDefaults(defineProps<Props>(), {});

interface Emits {
  "update:value": [value: boolean];
}

const emit = defineEmits<Emits>();

const show = ref(false);
const visible = ref(false);

const getNoticeIcon = (type: number) =>
  type === 2 ? "ri:megaphone-line" : "ri:notification-3-line";

/** 通知数据统一由 store 持有：头部铃铛与本面板共用同一次请求与已读状态。 */
const noticeList = computed<NoticeItem[]>(() =>
  noticeStore.noticeList.map((item) => ({
    id: item.id,
    title: item.notice_title ?? "",
    time: item.created_time ?? "",
    read: false,
    type: Number(item.notice_type) || 1,
  }))
);

watch(visible, (v) => {
  // 打开面板时刷新一次，保持与原先「每次展开取最新通知」的行为；头部挂载不再重复请求
  if (v) void noticeStore.getNotice(true);
});

const handleViewAnnouncements = () => {
  router.push("/system/notice");
  emit("update:value", false);
};

const handleViewApprovals = () => {
  router.push("/workflow/inbox");
  emit("update:value", false);
};

const handleMarkAsRead = (index: number) => {
  const item = noticeList.value[index];
  if (item) noticeStore.markAsRead(item.id);
};

async function openApproval(item: PerfApprovalNotification) {
  const user = userStore.basicInfo;
  if (item.biz_type === "contract_evaluation") {
    // 发起考核通知：直接进入该部门本周期的 P7.1 完成情况录入
    try {
      await noticeStore.markApprovalNotificationRead(item.id);
    } catch {
      // 已读保存失败时仍跳转，避免挡住业务操作。
    }
    emit("update:value", false);
    await router.push({
      path: "/review/self",
      query: {
        dept_id: item.dept_id == null ? undefined : String(item.dept_id),
        period_id: item.period_id == null ? undefined : String(item.period_id),
      },
    });
    return;
  }
  if (item.biz_type === "contract_section") {
    // 段位提交通知：直接回到该部门本周期的目标制定页汇总
    try {
      await noticeStore.markApprovalNotificationRead(item.id);
    } catch {
      // 已读保存失败时仍跳转，避免挡住业务操作。
    }
    emit("update:value", false);
    await router.push({
      path: "/contract/target",
      query: {
        dept_id: item.dept_id == null ? undefined : String(item.dept_id),
        period_id: item.period_id == null ? undefined : String(item.period_id),
      },
    });
    return;
  }
  const canOpenContractTask = item.biz_type === "contract" || item.biz_type === "contract_sign";
  if (
    !canOpenContractTask &&
    item.role_code &&
    !user.roles?.some((role) => role.duty_code === item.role_code)
  ) {
    ElMessage.warning(t("notice.switchApprovalIdentity", { node: item.node_name }));
    return;
  }
  try {
    await noticeStore.markApprovalNotificationRead(item.id);
  } catch {
    // 已读保存失败时仍打开单据，方便继续处理。
  }
  emit("update:value", false);
  await router.push({
    path: "/workflow/inbox",
    query: {
      approvalType: item.biz_type,
      approvalId: String(item.biz_id),
      approvalInstance: item.instance_id == null ? undefined : String(item.instance_id),
      ...(item.task_id == null ? {} : { approvalTask: String(item.task_id) }),
      ...(canOpenContractTask ? { openTask: "1" } : {}),
    },
  });
}

const showNotice = (open: boolean) => {
  if (open) {
    visible.value = true;
    setTimeout(() => {
      show.value = true;
    }, 5);
  } else {
    show.value = false;
    setTimeout(() => {
      visible.value = false;
    }, 350);
  }
};

watch(
  () => props.value,
  (newValue) => {
    showNotice(newValue);
  }
);
</script>

<style scoped>
@reference '@styles/tailwind.css';

.fa-notification-panel {
  @apply absolute 
  top-14.5
  right-5 
  w-90 
  h-125
  overflow-hidden 
  transition-all 
  duration-300
  origin-top 
  will-change-[top,left] 
  max-[640px]:top-16.25
  max-[640px]:right-0
  max-[640px]:w-full 
  max-[640px]:h-[80vh];
}

.fa-notification-panel.fa-notification-panel {
  border-radius: calc(var(--custom-radius) + 2px) !important;
}

.scrollbar-thin::-webkit-scrollbar {
  width: 5px !important;
}

.dark .scrollbar-thin::-webkit-scrollbar-track {
  background-color: var(--default-box-color);
}

.dark .scrollbar-thin::-webkit-scrollbar-thumb {
  background-color: var(--fa-scrollbar-thumb-dark) !important;
}
</style>
