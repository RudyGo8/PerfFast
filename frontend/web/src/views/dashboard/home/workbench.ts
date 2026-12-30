import { computed } from "vue";
import { useRouter } from "vue-router";
import { useMenuStore } from "@stores";
import type { AppRouteRecord } from "@/types/router";

export function percentage(part: number, total: number) {
  return total ? `${((part / total) * 100).toFixed(1)}%` : "—";
}

// SopFast 门户以当前导航树为准，排除目录、隐藏按钮和外部页面。
export function useWorkbenchNavigation() {
  const menu = useMenuStore();
  const router = useRouter();
  const pages = computed(() => {
    const allowed = new Map<string, AppRouteRecord>();
    const collect = (items: AppRouteRecord[]) => {
      for (const item of items) {
        if (item.meta.isHide || item.meta.isAuthButton || item.meta.link || item.meta.isIframe)
          continue;
        if (item.children?.length) collect(item.children);
        else if (
          item.name &&
          item.path !== "/dashboard" &&
          item.path.startsWith("/") &&
          router.hasRoute(item.name)
        ) {
          allowed.set(String(item.name), item);
        }
      }
    };
    collect(menu.menuList);
    return allowed;
  });
  const pageByPath = (path: string) => [...pages.value.values()].find((item) => item.path === path);
  const openPage = (page: AppRouteRecord) => router.push({ name: page.name });
  return { pages, pageByPath, openPage };
}
