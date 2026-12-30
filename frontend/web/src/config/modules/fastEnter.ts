/**
 * 快速入口配置
 * 包含：应用列表、快速链接等配置
 */
import type { FastEnterConfig } from "@/types/config";
import { $t } from "@/locales";

const fastEnterConfig: FastEnterConfig = {
  // 显示条件（屏幕宽度）
  minWidth: 1200,
  // 应用列表
  applications: [
    {
      name: $t("shared.config.fastEnter.app.user.name"),
      description: $t("shared.config.fastEnter.app.user.desc"),
      icon: "ri:user-settings-line",
      iconColor: "var(--vi-brand-teal)",
      enabled: true,
      order: 1,
      routeName: "User",
    },
    {
      name: $t("shared.config.fastEnter.app.role.name"),
      description: $t("shared.config.fastEnter.app.role.desc"),
      icon: "ri:shield-user-line",
      iconColor: "var(--vi-brand-orange)",
      enabled: true,
      order: 2,
      routeName: "Role",
    },
  ],
  // 快速链接
  quickLinks: [
    {
      name: $t("common.login"),
      enabled: true,
      order: 1,
      routeName: "Login",
    },
    {
      name: $t("login.register"),
      enabled: true,
      order: 2,
      routeName: "Login",
    },
    {
      name: $t("login.forgetPwd"),
      enabled: true,
      order: 3,
      routeName: "Login",
    },
    {
      name: $t("shared.config.fastEnter.link.fireworks"),
      enabled: true,
      order: 4,
      isDialog: true,
    },
    {
      name: $t("shared.config.fastEnter.link.log"),
      enabled: true,
      order: 5,
      routeName: "Log",
    },
    {
      name: $t("navbar.profile"),
      enabled: true,
      order: 6,
      routeName: "FastlinkProfile",
    },
  ],
};

export default Object.freeze(fastEnterConfig);
