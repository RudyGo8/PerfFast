import { request } from "@utils";
import type { ExtendedRequestConfig } from "@/utils/http";

const API_PATH = "/system/auth";

/** 方案提供方 */
export type OAuthProvider = "wechat" | "qq" | "github" | "gitee" | "feishu";

/** 第三方登录渠道开关 */
export interface OAuthProviderInfo {
  provider: OAuthProvider;
  label: string;
  enabled: boolean;
}

const AuthAPI = {
  /**
   * 登录
   * @param body 登录参数
   * @returns 登录响应
   */
  login(body: LoginFormData) {
    return request<ApiResponse<LoginResult>>({
      url: `${API_PATH}/login`,
      method: "post",
      headers: {
        "Content-Type": "multipart/form-data",
      },
      data: body,
    });
  },

  refreshToken(refreshToken: string) {
    return request<ApiResponse<JWTOut>>({
      url: `${API_PATH}/token/refresh`,
      method: "post",
      data: refreshToken,
    });
  },

  getCaptcha() {
    return request<ApiResponse<CaptchaInfo>>({
      url: `${API_PATH}/captcha/get`,
      method: "get",
    });
  },

  logout(body: string) {
    return request<ApiResponse>({
      url: `${API_PATH}/logout`,
      method: "post",
      data: body,
    });
  },

  /** 拼图滑块释放后交由后端校验位置 */
  sliderComplete(captchaKey: string, position?: number) {
    return request<ApiResponse<{ captcha_key: string; verified: boolean }>>({
      url: `${API_PATH}/captcha/slider/complete`,
      method: "post",
      data: { captcha_key: captchaKey, position },
    });
  },

  /** 第三方登录渠道开关（未开启的渠道隐藏入口） */
  oauthProviders() {
    return request<ApiResponse<OAuthProviderInfo[]>>({
      url: `${API_PATH}/oauth/providers`,
      method: "get",
    });
  },

  /** 飞书授权回调的一次性票据换取系统 JWT（60 秒有效、一次性消费） */
  exchangeOAuthTicket(ticket: string) {
    return request<ApiResponse<JWTOut>>({
      url: `${API_PATH}/oauth/ticket/exchange`,
      method: "post",
      data: { ticket },
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },
};

export default AuthAPI;

// ─── Auth 类型定义 ───

/** 登录表单 */
export interface LoginFormData {
  username: string;
  password: string;
  captcha_key?: string;
  captcha?: string;
  remember?: boolean;
  login_type?: string;
}

/** JWT 响应 (JWTOutSchema) */
export interface JWTOut {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

/** 登录成功返回 */
export type LoginResult = JWTOut;

/** 验证码信息 */
export interface CaptchaInfo {
  enable: boolean;
  key: string;
  img_base: string;
  piece_base: string;
  piece_y: number;
  piece_width: number;
  piece_height: number;
  bg_width: number;
  bg_height: number;
}
