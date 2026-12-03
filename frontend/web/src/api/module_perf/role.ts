import { request } from "@utils";
import type { PerfRoleCode } from "@/api/module_perf/types";

const API_PATH = "/perf/role";

/** 可授予绩效职责的角色。 */
export interface PerfRoleItem extends BaseType {
  name?: string;
  code?: string;
  duty_code?: PerfRoleCode | null;
  description?: string;
  status?: number;
  /** 周期责任角色：只能通过组织架构人员映射维护 */
  period_managed?: boolean;
}

const PerfRoleAPI = {
  listRole() {
    return request<ApiResponse<PerfRoleItem[]>>({
      url: `${API_PATH}/list`,
      method: "get",
    });
  },
};

export default PerfRoleAPI;
