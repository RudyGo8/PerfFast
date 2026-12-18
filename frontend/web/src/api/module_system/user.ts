import { request } from "@utils";
import { type MenuTable, type MenuForm } from "@/api/module_system/menu";

const API_PATH = "/system/user";

export interface OptionItem {
  value: number;
  label: string;
}

interface PermissionSource {
  id: number;
  name: string;
  roles: string[];
}

export interface PermissionPreview {
  enabled: boolean;
  admin: boolean;
  menus: PermissionSource[];
  actions: Record<string, string[]>;
  departments: PermissionSource[];
  unrestricted_by: string[];
  contract_unrestricted_by: string[];
  period_id: number | null;
  mapped: boolean;
  responsibilities: PermissionSource[];
}

export const UserAPI = {
  permissionPreview(id: number, period_id?: number) {
    return request<ApiResponse<PermissionPreview>>({
      url: `${API_PATH}/permission-preview/${id}`,
      method: "get",
      params: { period_id },
    });
  },

  getCurrentUserInfo(checkDataScope?: boolean) {
    return request<ApiResponse<UserInfo>>({
      url: `${API_PATH}/current/info`,
      method: "get",
      params: checkDataScope === false ? { check_data_scope: false } : undefined,
    });
  },

  uploadCurrentUserAvatar(body: FormData) {
    return request<ApiResponse<UploadFilePath>>({
      url: `/common/file/upload?upload_type=avatar`,
      method: "post",
      data: body,
      headers: { "Content-Type": "multipart/form-data" },
    });
  },

  updateCurrentUserInfo(body: InfoFormState) {
    return request<ApiResponse<UserInfo>>({
      url: `${API_PATH}/current/info/update`,
      method: "put",
      data: body,
    });
  },

  changeCurrentUserPassword(body: PasswordFormState) {
    return request<ApiResponse>({
      url: `${API_PATH}/password/change`,
      method: "put",
      data: body,
    });
  },

  resetUserPassword(id: number, body: ResetPasswordForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/password/reset/${id}`,
      method: "put",
      data: body,
    });
  },

  forgetPassword(body: ForgetPasswordForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/password/forget`,
      method: "post",
      data: body,
    });
  },

  register(body: RegisterForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/register`,
      method: "post",
      data: body,
    });
  },

  listUser(query: UserPageQuery) {
    return request<ApiResponse<PageResult<UserInfo>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  detailUser(id: number) {
    return request<ApiResponse<UserInfo>>({
      url: `${API_PATH}/detail/${id}`,
      method: "get",
    });
  },

  /** 用户管理「角色」筛选选项：实际启用的标准角色 */
  listRoleOptions() {
    return request<ApiResponse<OptionItem[]>>({
      url: `${API_PATH}/role/options`,
      method: "get",
    });
  },

  /** 用户管理「责任部门」筛选选项：当前考核周期人员映射中的实际考核部门 */
  listResponsibleDeptOptions() {
    return request<ApiResponse<OptionItem[]>>({
      url: `${API_PATH}/responsible-dept/options`,
      method: "get",
    });
  },

  createUser(body: UserForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  updateUser(id: number, body: UserForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },

  deleteUser(body: number[]) {
    return request<ApiResponse>({
      url: `${API_PATH}/delete`,
      method: "delete",
      data: body,
    });
  },

  batchUser(body: BatchType) {
    return request<ApiResponse>({
      url: `${API_PATH}/status/batch`,
      method: "patch",
      data: body,
    });
  },

  exportUser(query: UserPageQuery) {
    return request<Blob>({
      url: `${API_PATH}/export`,
      method: "post",
      data: query,
      responseType: "blob",
    });
  },

  downloadTemplateUser() {
    return request<Blob>({
      url: `${API_PATH}/import/template`,
      method: "get",
      responseType: "blob",
    });
  },

  importUser(body: FormData) {
    return request<ApiResponse>({
      url: `${API_PATH}/import/data`,
      method: "post",
      data: body,
      headers: {
        "Content-Type": "multipart/form-data",
      },
    });
  },
};

export default UserAPI;

export interface ForgetPasswordForm {
  username: string;
}

export interface RegisterForm {
  username: string;
  password: string;
  confirmPassword: string;
  name?: string;
}

export interface UserPageQuery extends PageQuery, UserByQueryParams {
  /** current=当前考核周期责任人员及系统账号（默认），all=全部保留账号 */
  roster_scope?: "current" | "all";
  /** 关键词：姓名 / 账号 / 工号模糊匹配 */
  keyword?: string;
  username?: string;
  name?: string;
  employee_no?: string;
  role_id?: number;
  /** 所属部门（sys_user.dept_id） */
  dept_id?: number;
  /** 当前周期责任部门（周期映射授权），与 dept_id 分开查询 */
  responsible_dept_id?: number;
  mobile?: string;
  email?: string;
  status?: number;
}

export interface searchSelectDataType {
  name?: string;
  status?: number;
}

export interface UserInfo extends BaseType {
  username?: string;
  employee_no?: string | null;
  name?: string;
  avatar?: string;
  email?: string;
  mobile?: string;
  gender?: string;
  password?: string;
  menus?: MenuTable[];
  dept?: deptTreeType;
  dept_id?: deptTreeType["id"];
  dept_name?: deptTreeType["name"];
  roles?: roleSelectorType[];
  role_names?: roleSelectorType["name"][];
  role_ids?: roleSelectorType["id"][];
  system_role_ids?: number[];
  /** 系统角色（含管理员），用于「角色」列直接展示 */
  system_roles?: { code: string; name: string }[];
  /** 有效业务角色（含当前周期责任角色） */
  business_roles?: { code: string; name: string }[];
  /** 当前周期责任部门（只读） */
  responsible_depts?: { id: number; name: string; roles: string[] }[];
  positions?: positionSelectorType[];
  position_names?: positionSelectorType["name"][];
  position_ids?: positionSelectorType["id"][];
  is_superuser?: boolean;
  /** 管理员账号资格（is_superuser 或 SUPER_ADMIN 角色） */
  is_admin?: boolean;
  /** 管理员全权是否生效（账号有资格且当前为管理员身份） */
  admin_privilege?: boolean;

  last_login?: string;
  created_by?: CommonType;
  updated_by?: CommonType;
  deleted_by?: CommonType;
  gitee_login?: string;
  github_login?: string;
  wx_login?: string;
  qq_login?: string;
  status?: number;
  description?: string;
}

export interface deptTreeType {
  id?: number;
  name?: string;
  parent_id?: number;
  children?: deptTreeType[];
}

export interface roleSelectorType {
  id?: number;
  name?: string;
  code?: string;
  duty_code?: string | null;
  status?: number;
  description?: string;
  menus?: MenuForm[];
}

export interface positionSelectorType {
  id?: number;
  name?: string;
  status?: number;
  description?: string;
}

export interface InfoFormState {
  id?: number;
  name?: string;
  gender?: string;
  mobile?: string;
  email?: string;
  username?: string;
  dept_name?: string;
  dept?: deptTreeType;
  positions?: positionSelectorType[];
  roles?: roleSelectorType[];
  avatar?: string;
  created_time?: string;
  updated_time?: string;
  status?: number;
  description?: string;
  gitee_login?: string;
  github_login?: string;
  wx_login?: string;
  qq_login?: string;
}

export interface PasswordFormState {
  old_password: string;
  new_password: string;
  confirm_password: string;
}

export interface ResetPasswordForm {
  password: string;
}

export interface UserForm extends BaseFormType {
  username?: string;
  employee_no?: string | null;
  name?: string;
  dept_id?: number;
  dept_name?: string;
  role_ids?: number[];
  role_names?: string[];
  position_ids?: number[];
  position_names?: string[];
  password?: string;
  gender?: string;
  email?: string;
  mobile?: string;
  is_superuser?: boolean;
  avatar?: string;
  status?: number;
  description?: string;
}

export interface CurrentUserFormState {
  name?: string;
  gender?: string;
  mobile?: string;
  email?: string;
  avatar?: string;
}
