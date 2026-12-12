/**
 * Vitest 全局初始化：挂载组件时默认安装 i18n。
 *
 * 组件里用 useI18n() 取词，单测直接 mount 时必须先 app.use(i18n)，
 * 否则 setup 抛「Need to install with `app.use` function」。
 */
import { config } from "@vue/test-utils";
import i18n from "@/locales";

config.global.plugins = [i18n];

// jsdom 未实现 matchMedia；@vueuse/core 的 useWindowSize（筛选栏窄屏适配）依赖它。
if (!window.matchMedia) {
  window.matchMedia = (query: string): MediaQueryList =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => undefined,
      removeListener: () => undefined,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    }) as MediaQueryList;
}
