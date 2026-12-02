import { defineStore } from "pinia";
import { ref } from "vue";
import type { RouteLocationNormalized } from "vue-router";

export interface RecentVisit {
  name: string;
  path: string;
  visitedAt: number;
}

export const useRecentVisitsStore = defineStore(
  "recentVisitsStore",
  () => {
    const visitsByUser = ref<Record<string, RecentVisit[]>>({});

    function recordVisit(
      userId: string | number,
      route: Pick<RouteLocationNormalized, "name" | "path" | "meta">
    ) {
      const key = String(userId ?? "").trim();
      const { name, path, meta } = route;
      if (
        !key ||
        typeof name !== "string" ||
        !name.trim() ||
        name === "Home" ||
        path === "/dashboard" ||
        !path.startsWith("/") ||
        path.startsWith("//") ||
        !meta.title?.trim() ||
        meta.hidden ||
        meta.isHide ||
        meta.isAuthButton ||
        meta.link ||
        meta.isIframe
      )
        return;

      visitsByUser.value[key] = [
        { name, path, visitedAt: Date.now() },
        ...(visitsByUser.value[key] ?? []).filter((visit) => visit.name !== name),
      ].slice(0, 6);
    }

    function clearVisits(userId: string | number) {
      delete visitsByUser.value[String(userId)];
    }

    return { visitsByUser, recordVisit, clearVisits };
  },
  {
    persist: {
      key: "recent-visits",
      storage: localStorage,
      pick: ["visitsByUser"],
    },
  }
);
