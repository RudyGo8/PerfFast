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
