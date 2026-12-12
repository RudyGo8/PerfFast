import { $t } from "@/locales";

/**
 * 页面切换动画枚举
 */
export const enum PageSwitchingAnimationEnum {
  /**
   * 无动画
   */
  NONE = "none",
  /**
   * 淡入淡出
   */
  FADE = "fade",
  /**
   * 平滑切换
   */
  FADE_SLIDE = "fade-slide",
  /**
   * 缩放切换
   */
  FADE_SCALE = "fade-scale",
  /**
   * 左右滑动
   */
  SLIDE_LEFT_RIGHT = "slide-left-right",
  /**
   * 缩放进出
   */
  ZOOM_IN_OUT = "zoom-in-out",
  /**
   * 上下滑动
   */
  SLIDE_UP_DOWN = "slide-up-down",
  /**
   * 弹性效果
   */
  BOUNCE = "bounce",
}
export const PageSwitchingAnimationOptions: Record<string, OptionType> = {
  none: { value: "none", label: $t("settings.none") },
  fade: { value: "fade", label: $t("settings.fade") },
  "fade-slide": { value: "fade-slide", label: $t("settings.fade-slide") },
  "fade-scale": { value: "fade-scale", label: $t("settings.fade-scale") },
  "slide-left-right": { value: "slide-left-right", label: $t("settings.slide-left-right") },
  "zoom-in-out": { value: "zoom-in-out", label: $t("settings.zoom-in-out") },
  "slide-up-down": { value: "slide-up-down", label: $t("settings.slide-up-down") },
  bounce: { value: "bounce", label: $t("settings.bounce") },
};
