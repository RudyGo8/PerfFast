import { request } from "@utils";

const MODEL_PATH = "/ai/model";
const PROMPT_PATH = "/ai/prompt";

export type AiModelProvider = "openai" | "anthropic" | "custom" | "local";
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
