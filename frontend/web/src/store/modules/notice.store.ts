/**
 * 通知状态管理模块
 *
 * 提供系统通知的状态管理和持久化
 *
 * ## 主要功能
 *
 * - 通知列表获取和管理
 * - 已读通知标记
 * - 批量标记已读
 * - 通知数量统计
 * - 已读状态持久化
 *
 * ## 使用场景
 *
 * - 通知中心展示
 * - 未读通知提醒
 * - 通知阅读状态跟踪
 * - 登录后的通知加载
 *
 * ## 持久化
 *
 * - 使用 localStorage 存储
 * - 已读通知ID集合持久化
 * - 刷新页面后保留已读状态
 *
 * @module store/modules/notice.store
 * @author FastapiAdmin Team
 */
import { store } from "@stores";
import PerfInboxAPI, { type PerfApprovalNotification } from "@/api/module_perf/inbox";
import NoticeAPI, { NoticeTable } from "@/api/module_system/notice";
import { defineStore } from "pinia";
import { computed, ref } from "vue";

export const useNoticeStore = defineStore(
  "noticeStore",
  () => {
    // 通知列表
    const noticeList = ref<NoticeTable[]>([]);
    // 通知总数
    const total = ref(0);
    const approvalNotifications = ref<PerfApprovalNotification[]>([]);
    const approvalUnread = ref(0);
    const bellUnread = computed(() => total.value + approvalUnread.value);
    let approvalRequest: Promise<void> | undefined;
    let approvalVersion = 0;
    let approvalSession = 0;
    // 是否已加载通知
    const isNoticeLoaded = ref(false);
    // 已读通知ID集合（前端持久化，避免刷新后重复展示）
    const readIds = ref<number[]>([]);
    /** 进行中的请求：头部铃铛与通知面板同时挂载时只发一次 */
    let pending: Promise<void> | null = null;

    /**
     * 获取通知列表
     * @param force 是否强制刷新
     */
    async function getNotice(force = false) {
      if (!force && isNoticeLoaded.value) return;
      if (pending) return pending;
      pending = (async () => {
        const response = await NoticeAPI.listNoticeAvailable();
        const items = Array.isArray(response.data?.data) ? response.data.data : [];
        applyNoticeItems(items);
      })().finally(() => {
        pending = null;
      });
      return pending;
    }

    function applyNoticeItems(items: NoticeTable[]) {
      const readSet = new Set(readIds.value);
      const filtered = items.filter(
        (item: NoticeTable) => item.id !== undefined && !readSet.has(item.id as number)
      );
      noticeList.value = filtered;
      total.value = filtered.length;
      isNoticeLoaded.value = true;
    }

    function getApprovalNotifications() {
      if (approvalRequest) return approvalRequest;
      const version = approvalVersion;
      const request = PerfInboxAPI.approvalNotifications()
        .then(({ data }) => {
          if (approvalVersion !== version) return;
          approvalNotifications.value = data.data.items;
          approvalUnread.value = data.data.unread;
        })
        .catch(() => {
          // 后台轮询异常时保留最后一次成功结果。
        })
        .finally(() => {
          if (approvalRequest === request) approvalRequest = undefined;
        });
      approvalRequest = request;
      return request;
    }

    async function markApprovalNotificationRead(id: number) {
      const session = approvalSession;
      await PerfInboxAPI.markApprovalNotificationRead(id);
      if (approvalSession !== session) return;
      approvalVersion++;
      approvalRequest = undefined;
      if (approvalNotifications.value.some((item) => item.id === id)) {
        approvalNotifications.value = approvalNotifications.value.filter((item) => item.id !== id);
        approvalUnread.value = Math.max(0, approvalUnread.value - 1);
      }
    }

    function clearApprovalNotifications() {
      approvalSession++;
      approvalVersion++;
      approvalRequest = undefined;
      approvalNotifications.value = [];
      approvalUnread.value = 0;
    }

    /**
     * 标记单条通知为已读
     * @param id 通知ID
     */
    const markAsRead = (id?: number) => {
      if (id === undefined) return;
      if (!readIds.value.includes(id)) {
        readIds.value.push(id);
      }
      // 同步过滤当前列表
      noticeList.value = noticeList.value.filter((item) => item.id !== id);
      total.value = noticeList.value.length;
    };

    /**
     * 标记当前列表全部为已读
     * @param ids 指定的通知ID数组，不传则标记所有
     */
    const markAllAsRead = (ids: number[] = []) => {
      const targets = ids.length
        ? ids
        : noticeList.value.map((item) => item.id!).filter((id): id is number => id !== undefined);
      const readSet = new Set(readIds.value);
      targets.forEach((id) => {
        if (!readSet.has(id)) readIds.value.push(id);
      });
      // 同步过滤当前列表
      noticeList.value = noticeList.value.filter(
        (item) => item.id !== undefined && !readIds.value.includes(item.id as number)
      );
      total.value = noticeList.value.length;
    };

    /**
     * 清空用户通知信息（用于登出）
     */
    const clearUserInfo = () => {
      clearApprovalNotifications();
      noticeList.value = [];
      total.value = 0;
      isNoticeLoaded.value = false;
      readIds.value = [];
    };

    return {
      noticeList,
      total,
      approvalNotifications,
      bellUnread,
      isNoticeLoaded,
      readIds,
      getNotice,
      getApprovalNotifications,
      markApprovalNotificationRead,
      clearApprovalNotifications,
      markAsRead,
      markAllAsRead,
      clearUserInfo,
    };
  },
  {
    persist: {
      key: "notice",
      storage: localStorage,
      pick: ["readIds"],
    },
  }
);

export function useNoticeStoreHook() {
  return useNoticeStore(store);
}
