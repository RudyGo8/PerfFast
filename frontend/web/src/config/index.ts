/**
 * 系统全局配置
 *
 * 这是系统的核心配置文件，集中管理所有全局配置项。
 * 包含系统信息、主题样式、菜单布局、颜色方案等所有可配置项。
 *
 * ## 主要功能
 *
 * - 系统信息 - 系统名称等基础信息
 * - 主题配置 - 亮色/暗色/自动主题的样式配置
 * - 菜单配置 - 菜单布局、主题、宽度等配置
 * - 颜色方案 - 系统主色和预设颜色列表
 * - 快速入口 - 快速入口应用和链接配置
 * - 顶部栏配置 - 顶部栏功能模块配置
 *
 * ## 配置项说明
 *
 * - systemInfo: 系统基础信息（名称等）
 * - systemThemeStyles: 系统主题样式映射
 * - settingThemeList: 可选的系统主题列表
 * - menuLayoutList: 可选的菜单布局列表
 * - themeList: 菜单主题样式列表
 * - darkMenuStyles: 暗黑模式下的菜单样式
 * - systemMainColor: 预设的系统主色列表
 * - fastEnter: 快速入口配置
 * - headerBar: 顶部栏功能配置
 *
 * @module config
 * @author FastapiAdmin Team
 */

import { configImages } from "./assets/images";
import fastEnterConfig from "./modules/fastEnter";
import { headerBarConfig } from "./modules/headerBar";
import { SystemThemeEnum, MenuTypeEnum, MenuThemeEnum } from "@/enums/appEnum";
import type { SystemConfig } from "@/types/config";

const appConfig: SystemConfig = {
  // 系统信息
  systemInfo: {
    name: "PerfFast", // 系统名称
  },
  // 系统主题
  systemThemeStyles: {
    [SystemThemeEnum.LIGHT]: { className: "" },
    [SystemThemeEnum.DARK]: { className: SystemThemeEnum.DARK },
  },
  // 系统主题列表
  settingThemeList: [
    {
      name: "Light",
      theme: SystemThemeEnum.LIGHT,
      color: ["#F5F5F5", "#FFFFFF"],
      leftLineColor: "#E3E3E3",
      rightLineColor: "#E3E3E3",
      img: configImages.themeStyles.light,
    },
    {
      name: "Dark",
      theme: SystemThemeEnum.DARK,
      color: ["#292F34"],
      leftLineColor: "#3C454D",
      rightLineColor: "#3C454D",
      img: configImages.themeStyles.dark,
    },
    {
      name: "System",
      theme: SystemThemeEnum.AUTO,
      color: ["#FFFFFF", "#292F34"],
      leftLineColor: "#E3E3E3",
      rightLineColor: "#3C454D",
      img: configImages.themeStyles.system,
    },
  ],
  // 菜单布局列表
  menuLayoutList: [
    { name: "Left", value: MenuTypeEnum.LEFT, img: configImages.menuLayouts.vertical },
    { name: "Top", value: MenuTypeEnum.TOP, img: configImages.menuLayouts.horizontal },
    { name: "Mixed", value: MenuTypeEnum.TOP_LEFT, img: configImages.menuLayouts.mixed },
    {
      name: "Dual Column",
      value: MenuTypeEnum.DUAL_MENU,
      img: configImages.menuLayouts.dualColumn,
    },
  ],
  // 菜单主题列表
  themeList: [
    {
      theme: MenuThemeEnum.DESIGN,
      background: "var(--vi-sidebar-bg)",
      systemNameColor: "var(--vi-sidebar-title)",
      iconColor: "var(--vi-sidebar-text)",
      textColor: "var(--vi-sidebar-text)",
      img: configImages.menuStyles.design,
    },
    {
      theme: MenuThemeEnum.DARK,
      background: "var(--vi-sidebar-bg)",
      systemNameColor: "var(--vi-sidebar-title)",
      iconColor: "var(--vi-sidebar-text)",
      textColor: "var(--vi-sidebar-text)",
      img: configImages.menuStyles.dark,
    },
    {
      theme: MenuThemeEnum.LIGHT,
      background: "var(--vi-sidebar-bg)",
      systemNameColor: "var(--vi-sidebar-title)",
      iconColor: "var(--vi-sidebar-text)",
      textColor: "var(--vi-sidebar-text)",
      img: configImages.menuStyles.light,
    },
  ],
  // 暗黑模式菜单样式
  darkMenuStyles: [
    {
      theme: MenuThemeEnum.DARK,
      background: "var(--vi-sidebar-bg)",
      systemNameColor: "var(--vi-sidebar-title)",
      iconColor: "var(--vi-sidebar-text)",
      textColor: "var(--vi-sidebar-text)",
    },
  ],
  // 系统主色
  // 能量橙为交互主色；性能蓝用于辅助识别，避免深色主题中的文字操作失去对比度。
  systemMainColor: ["#DE491D"] as const,
  // 快速入口配置
  fastEnter: fastEnterConfig,
  // 顶部栏功能配置
  headerBar: headerBarConfig,
};

export default Object.freeze(appConfig);
