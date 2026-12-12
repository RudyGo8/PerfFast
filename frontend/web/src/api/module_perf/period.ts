import { request } from "@utils";

const API_PATH = "/perf/period";

/** 考核周期 */
export interface PerfPeriodItem extends BaseType {
  period_code?: string;
  name?: string;
  /** 周期类型（半年度/年度） */
  period_type?: string;
  start_date?: string;
  end_date?: string;
  is_current?: boolean;
  status?: number;
}

export interface PerfPeriodQuery extends PageQuery {
  period_code?: string;
  name?: string;
  status?: number;
}

export interface PerfPeriodForm extends BaseFormType {
  period_code?: string;
  name?: string;
  period_type?: string;
  start_date?: string;
  end_date?: string;
  status?: number;
}

const PerfPeriodAPI = {
  listPeriod(query: PerfPeriodQuery) {
    return request<ApiResponse<PageResult<PerfPeriodItem>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  createPeriod(body: PerfPeriodForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  updatePeriod(id: number, body: PerfPeriodForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },

  setCurrentPeriod(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/current/${id}`,
      method: "patch",
    });
  },
};

export default PerfPeriodAPI;
