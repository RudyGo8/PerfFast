import { request } from "@utils";
import type { PerfRoleCode } from "@/api/module_perf/types";

const API_PATH = "/perf/role";

/** 绩效业务角色（8 个，只读） */
export interface PerfRoleItem extends BaseType {
  name?: string;
  code?: PerfRoleCode;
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
