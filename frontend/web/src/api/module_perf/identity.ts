import { request } from "@utils";

const API_PATH = "/perf/user";

/**
 * 绩效身份：被考核人（按部门）/ 职能角色 / 管理员。
 * 切换后后端按该身份收敛数据范围与按钮权限，会话级生效。
 */
export type PerfIdentityKind = "dept" | "role" | "admin";

export interface PerfIdentityItem {
  key: string;
  kind: PerfIdentityKind;
  role_code: string;
  role_name: string;
  dept_id?: number | null;
  dept_name?: string | null;
  label: string;
}

export interface PerfIdentityList {
  items: PerfIdentityItem[];
  /** 当前生效身份键；null 表示未切换（沿用角色聚合） */
  active: string | null;
  /** 建议默认身份（管理员默认非管理员身份） */
  default_key: string | null;
  /** 会话里的身份已失效，需要重新选择 */
  stale: boolean;
}

const PerfIdentityAPI = {
  /** 查询本人可切换的身份；period_id 传入时部门身份按该周期映射计算 */
  options(periodId?: number) {
    return request<ApiResponse<PerfIdentityList>>({
      url: `${API_PATH}/identity/options`,
      method: "get",
      params: periodId ? { period_id: periodId } : undefined,
    });
  },

  /** 切换到指定身份（只能选本人当前拥有的身份） */
  switch(key: string) {
    return request<ApiResponse<PerfIdentityList>>({
      url: `${API_PATH}/identity/switch`,
      method: "post",
      data: { key },
    });
  },

  /** 退出身份，恢复角色聚合口径 */
  reset() {
    return request<ApiResponse<PerfIdentityList>>({
      url: `${API_PATH}/identity`,
      method: "delete",
    });
  },
};

export default PerfIdentityAPI;
