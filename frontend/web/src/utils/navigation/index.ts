import type { RouteLocationNormalized, RouteRecordRaw } from "vue-router";
import type { AppRouteRecord } from "@/types/router";
import { router } from "@/router";

import i18n, { $t } from "@/locales";
import AppConfig from "@/config";
import { useConfigStore, useSettingsStore, useWorktabStore } from "@stores";
import { IframeRouteManager } from "@/router";
import { useCommon } from "@/hooks/core/useCommon";

/**
 * 导航辅助：菜单标题格式化、外链与路由跳转、工作标签同步（`setWorktab`）、文档标题设置（`setPageTitle`）。
 *
 * 核心函数：
 * - `setPageTitle`     → 设置浏览器标题 `meta.title - 站点名`
 * - `formatMenuTitle`  → 菜单标题 i18n 解析（`menus.xxx` 键 → 翻译文本）
 * - `handleMenuJump`   → 菜单点击跳转（支持外链、iframe、子菜单递归）
 * - `setWorktab`       → 与路由同步工作栏标签页
 */
export type AppRouteRecordRaw = RouteRecordRaw & { hidden?: boolean };

/** 浏览器标题：meta.title 经 i18n 键或原文 + 站点名（优先从参数获取） */
export const setPageTitle = (to: RouteLocationNormalized): void => {
  const { title } = to.meta;
  if (!title) return;

  const configStore = useConfigStore();
  const siteName =
    configStore.configData.sys_name?.config_value?.trim() || AppConfig.systemInfo.name;

  document.title = `${formatMenuTitle(String(title))} - ${siteName}`;
};

/** 后端菜单中文名 → i18n key 映射（可见菜单项，不含按钮权限） */
const MENU_CN_MAP: Record<string, string> = {
  首页: "menuNames.home",
  工作台: "menuNames.workbench",
  战略管理: "menuNames.strategy",
  仪表盘: "menuNames.strategyDashboard",
  战略地图: "menuNames.strategyMap",
  季度监控: "menuNames.quarterlyTracking",
  季度跟踪: "menuNames.quarterlyTracking",
  策略管理: "menuNames.strategyManagement",
  经营合约编制: "menuNames.contractPreparation",
  目标制定: "menuNames.contractTarget",
  合约审核: "menuNames.contractApproval",
  合约签署: "menuNames.contractSigning",
  我的合约: "menuNames.myContracts",
  合约总表: "menuNames.contractSummary",
  经营合约评价: "menuNames.contractEvaluation",
  完成情况录入: "menuNames.completionEntry",
  经营合约初审: "menuNames.contractInitialReview",
  经营合约校准: "menuNames.contractCalibration",
  述职情况汇总: "menuNames.presentationSummary",
  组织绩效汇总: "menuNames.perfSummary",
  跨部门互评: "menuNames.crossReview",
  运营管理: "menuNames.operations",
  考核组织: "menuNames.assessmentOrg",
  考核排期: "menuNames.assessmentSchedule",
  工作排期: "menuNames.assessmentSchedule",
  编辑者授权: "menuNames.editorAuth",
  数据合集: "menuNames.dataCollection",
  业务审计: "menuNames.businessAudit",
  数据中心: "menuNames.dataCenter",
  审计中心: "menuNames.dataCenter",
  飞书组织树: "menuNames.feishuOrgTree",
  数据同步: "menuNames.dataSync",
  数据快照: "menuNames.dataSnapshots",
  数据源配置: "menuNames.dataSources",
  数据质量: "menuNames.dataQuality",
  流程管理: "menuNames.workflow",
  审批待办中心: "menuNames.approvalInbox",
  流程设计器: "menuNames.workflowDesigner",
  "AI 助手": "menuNames.aiAssistant",
  知识库管理: "menuNames.knowledgeBase",
  模型配置: "menuNames.modelConfig",
  "Prompt 配置": "menuNames.promptConfig",
  智能问答: "menuNames.aiChat",
  会话列表: "menuNames.aiSessions",
  后台任务: "menuNames.aiTasks",
  字段权限: "menuNames.fieldPermissions",
  调度器监控: "menuNames.schedulerMonitor",
  指标中心: "menuNames.metricCenter",
  指标管理: "menuNames.metricManagement",
  指标库: "menuNames.metricLibrary",
  战略指标库: "menuNames.metricLibrary",
  指标审批中心: "menuNames.metricApprovalCenter",
  待确认指标库: "menuNames.pendingMetricLibrary",
  系统管理: "menuNames.system",
  监控管理: "menuNames.monitor",
  接口管理: "menuNames.api",
  代码管理: "menuNames.code",
  AI管理: "menuNames.ai",
  任务管理: "menuNames.task",
  菜单管理: "menuNames.menuMgmt",
  字典管理: "menuNames.dict",
  参数管理: "menuNames.param",
  部门管理: "menuNames.dept",
  岗位管理: "menuNames.post",
  角色管理: "menuNames.role",
  用户管理: "menuNames.user",
  日志管理: "menuNames.log",
  公告管理: "menuNames.notice",
  工单管理: "menuNames.ticket",
  版本管理: "menuNames.version",
  在线用户: "menuNames.onlineUsers",
  服务器监控: "menuNames.serverMonitor",
  缓存监控: "menuNames.cacheMonitor",
  Swagger文档: "menuNames.swagger",
  代码生成: "menuNames.codeGen",
  定时任务: "menuNames.cron",
  存储管理: "menuNames.storage",
  同事: "menuNames.colleague",
  打卡: "menuNames.checkin",
  消息: "menuNames.message",
  我的: "menuNames.profile",
};

export const formatMenuTitle = (title: string): string => {
  if (!title) return "";

  if (title.startsWith("menus.")) {
    if (i18n.global.te(title)) return $t(title);
    return title.split(".").pop() || title;
  }

  // 后端菜单返回中文名，查映射表翻译
  const key = MENU_CN_MAP[title];
  if (key && i18n.global.te(key)) return $t(key);

  return title;
};

export function isIframe(url: string): boolean {
  return url.startsWith("/outside/iframe/");
}

export const isNavigableMenuItem = (menuItem: AppRouteRecord): boolean => {
  if (!menuItem.path || !menuItem.path.trim()) return false;
  return !menuItem.meta?.isHide;
};

const normalizePath = (path: string): string => (path.startsWith("/") ? path : `/${path}`);

export const getFirstMenuPath = (menuList: AppRouteRecord[]): string => {
  if (!Array.isArray(menuList) || menuList.length === 0) return "";

  for (const menuItem of menuList) {
    if (!isNavigableMenuItem(menuItem)) continue;

    if (menuItem.children?.length) {
      const childPath = getFirstMenuPath(menuItem.children);
      if (childPath) return childPath;
    }

    return normalizePath(menuItem.path!);
  }

  return "";
};

export const openExternalLink = (link: string) => window.open(link, "_blank");

export const handleMenuJump = (item: AppRouteRecord, jumpToFirst: boolean = false) => {
  const { link, isIframe: menuIsIframe } = item.meta;
  if (link && !menuIsIframe) return openExternalLink(link);

  if (!jumpToFirst || !item.children?.length) return router.push(item.path);

  const findFirstLeafMenu = (items: AppRouteRecord[]): AppRouteRecord | undefined => {
    for (const child of items) {
      if (isNavigableMenuItem(child)) {
        return child.children?.length ? findFirstLeafMenu(child.children) || child : child;
      }
    }
    return undefined;
  };

  const firstChild = findFirstLeafMenu(item.children);
  if (!firstChild) return router.push(item.path);
  if (firstChild.meta?.link) return openExternalLink(firstChild.meta.link);
  return router.push(firstChild.path);
};

/**
 * 与路由同步工作栏：受 `meta.isHideTab`、`settings.showWorkTab`、首页路径影响。
 * - 开多标签或停留在首页：写入 `opened`（openTab）。
 * - 关多标签且非首页：仅 `syncCurrentFromRoute`，不把每一页压入 `opened`，但保证 `current` 与本次导航一致。
 */
export const setWorktab = (to: RouteLocationNormalized): void => {
  const worktabStore = useWorktabStore();
  const { meta, path, name, params, query } = to;
  if (meta.isHideTab) return;

  const routeNameStr = name != null ? String(name) : "";

  if (isIframe(path)) {
    const iframeRoute = IframeRouteManager.getInstance().findByPath(to.path);
    if (!iframeRoute?.meta) return;

    worktabStore.openTab({
      title: iframeRoute.meta.title,
      icon: meta.icon as string,
      path,
      name: routeNameStr,
      keepAlive: meta.keepAlive !== false,
      params,
      query,
    });

    return;
  }

  const tabPayload = {
    title: (meta.title as string) || "",
    icon: meta.icon as string,
    path,
    name: routeNameStr,
    keepAlive: meta.keepAlive !== false,
    params,
    query,
    fixedTab: meta.fixedTab as boolean,
  };

  if (useSettingsStore().showWorkTab || path === useCommon().homePath.value) {
    worktabStore.openTab(tabPayload);
  } else {
    worktabStore.syncCurrentFromRoute({
      path: tabPayload.path,
      name: tabPayload.name,
      title: tabPayload.title,
      icon: tabPayload.icon,
      keepAlive: tabPayload.keepAlive,
      params: tabPayload.params,
      query: tabPayload.query,
    });
  }
};
