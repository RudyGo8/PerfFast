import { request, type ExtendedRequestConfig } from "@utils";

const MODEL_PATH = "/ai/model";
const PROMPT_PATH = "/ai/prompt";

export type AiModelProvider = "openai" | "anthropic" | "custom" | "local";
export type AiModelPurpose = "fast" | "main" | "fallback" | "embedding" | "vision";
export interface AiModelBinding {
  purpose: AiModelPurpose;
  model_id: number;
  name: string;
  model_name: string;
}
export interface EffectiveModel {
  purpose: AiModelPurpose;
  model_name: string;
  model_id: number | null;
  source: "environment" | "environment_default" | "binding" | "global_default";
  env_fields: string[];
  thinking_mode: "on" | "off" | null;
  temperature: number | null;
  max_tokens: number | null;
  timeout_seconds: number | null;
}
export interface AiModelUsage {
  model_id: number | null;
  model: string;
  purpose: AiModelPurpose;
  calls: number;
  successes: number;
  fallbacks: number;
  p50_ms: number;
  p95_ms: number;
  total_tokens: number;
  measured_tokens: number;
}
export type AiPromptScene = "chat" | "rag" | "agent" | "custom";

/** 模型配置（响应不含密钥明文，只给是否已配置） */
export interface AiModelConfigItem {
  id?: number;
  name: string;
  provider: AiModelProvider;
  model_name: string;
  base_url: string;
  api_key_masked: string;
  params: Record<string, unknown>;
  is_default: boolean;
  status: number;
  remark: string;
  created_time?: string;
  updated_time?: string;
}

/** 模型配置表单（api_key 只写不读；留空表示不修改） */
export interface AiModelConfigForm {
  id?: number;
  name: string;
  provider: AiModelProvider;
  model_name: string;
  base_url: string;
  api_key?: string;
  params: Record<string, unknown>;
  is_default: boolean;
  status: number;
  remark: string;
}

export interface AiModelConfigQuery {
  page_no?: number;
  page_size?: number;
  keyword?: string;
  provider?: AiModelProvider;
  status?: number;
  is_default?: boolean;
}

export interface AiPromptTemplateItem {
  id?: number;
  code: string;
  name: string;
  scene: AiPromptScene;
  content: string;
  variables: string[];
  status: number;
  remark: string;
  created_time?: string;
  updated_time?: string;
}

export interface AiPromptTemplateForm {
  id?: number;
  code: string;
  name: string;
  scene: AiPromptScene;
  content: string;
  variables: string[];
  status: number;
  remark: string;
}

export interface AiPromptTemplateQuery {
  page_no?: number;
  page_size?: number;
  keyword?: string;
  scene?: AiPromptScene;
  status?: number;
}

const AiConfigAPI = {
  listModelBindings() {
    return request<ApiResponse<AiModelBinding[]>>({ url: `${MODEL_PATH}/bindings`, method: "get" });
  },
  setModelBindings(id: number, purposes: AiModelPurpose[]) {
    return request<ApiResponse<AiModelBinding[]>>({
      url: `${MODEL_PATH}/bindings/${id}`,
      method: "put",
      data: { purposes },
    });
  },
  effectiveModels() {
    return request<ApiResponse<EffectiveModel[]>>({
      url: `${MODEL_PATH}/effective`,
      method: "get",
    });
  },
  probeModel(id: number | null, purpose: AiModelPurpose) {
    return request<
      ApiResponse<{ ok: boolean; model_name: string; duration_ms: number; reason: string }>
    >({
      url: id === null ? `${MODEL_PATH}/probe` : `${MODEL_PATH}/probe/${id}`,
      method: "post",
      params: { purpose },
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },
  modelUsage(days: number) {
    return request<ApiResponse<AiModelUsage[]>>({
      url: `${MODEL_PATH}/usage`,
      method: "get",
      params: { days },
    });
  },
  listModels(query: AiModelConfigQuery) {
    return request<ApiResponse<PageResult<AiModelConfigItem>>>({
      url: `${MODEL_PATH}/list`,
      method: "get",
      params: query,
    });
  },
  modelDetail(id: number) {
    return request<ApiResponse<AiModelConfigItem>>({
      url: `${MODEL_PATH}/detail/${id}`,
      method: "get",
    });
  },
  createModel(body: Omit<AiModelConfigForm, "id">) {
    return request<ApiResponse>({
      url: `${MODEL_PATH}/create`,
      method: "post",
      data: body,
    });
  },
  updateModel(id: number, body: Omit<AiModelConfigForm, "id">) {
    return request<ApiResponse>({
      url: `${MODEL_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },
  setDefaultModel(id: number) {
    return request<ApiResponse>({
      url: `${MODEL_PATH}/default/${id}`,
      method: "patch",
    });
  },
  deleteModels(body: number[]) {
    return request<ApiResponse>({
      url: `${MODEL_PATH}/delete`,
      method: "delete",
      data: body,
    });
  },

  listPrompts(query: AiPromptTemplateQuery) {
    return request<ApiResponse<PageResult<AiPromptTemplateItem>>>({
      url: `${PROMPT_PATH}/list`,
      method: "get",
      params: query,
    });
  },
  promptDetail(id: number) {
    return request<ApiResponse<AiPromptTemplateItem>>({
      url: `${PROMPT_PATH}/detail/${id}`,
      method: "get",
    });
  },
  createPrompt(body: Omit<AiPromptTemplateForm, "id">) {
    return request<ApiResponse>({
      url: `${PROMPT_PATH}/create`,
      method: "post",
      data: body,
    });
  },
  updatePrompt(id: number, body: Omit<AiPromptTemplateForm, "id">) {
    return request<ApiResponse>({
      url: `${PROMPT_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },
  deletePrompts(body: number[]) {
    return request<ApiResponse>({
      url: `${PROMPT_PATH}/delete`,
      method: "delete",
      data: body,
    });
  },
};

export default AiConfigAPI;
