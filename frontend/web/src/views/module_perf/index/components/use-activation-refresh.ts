/**
 * KeepAlive 页面激活时按陈旧阈值刷新列表。
 *
 * 指标管理 / 指标库 / 待确认指标库互相影响（新增、收录、审批），
 * 切回页面超过 30s 时重新拉取，避免展示过期数据；短时间内来回切换不重复请求。
 */
export function useActivationRefresh(refresh: () => void | Promise<void>, staleMs = 30_000) {
  let activated = false;
  let lastLoadedAt = Date.now();

  onActivated(() => {
    if (!activated) {
      activated = true;
      lastLoadedAt = Date.now();
      return;
    }
    if (Date.now() - lastLoadedAt < staleMs) return;
    lastLoadedAt = Date.now();
    void refresh();
  });

  return {
    markLoaded: () => {
      lastLoadedAt = Date.now();
    },
  };
}
