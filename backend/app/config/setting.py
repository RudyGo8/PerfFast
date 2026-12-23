import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.common.enums import EnvironmentEnum
from app.config.db_url import build_redis_url, build_sqlalchemy_url
from app.config.path_conf import ENV_DIR, VERSION_FILE


class Settings(BaseSettings):
    """系统配置类"""

    model_config = SettingsConfigDict(
        env_file=ENV_DIR / f".env.{os.getenv('ENVIRONMENT')}",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,  # 区分大小写
    )

    # ================================================= #
    # ******************* 项目环境 ****************** #
    # ================================================= #
    ENVIRONMENT: EnvironmentEnum = EnvironmentEnum.DEV

    # ================================================= #
    # ******************* 服务器配置 ****************** #
    # ================================================= #
    SERVER_HOST: str = "0.0.0.0"  # 允许访问的IP地址
    SERVER_PORT: int = 8001  # 服务端口
    WORKERS: int = 1  # uvicorn worker 进程数（prod 环境可调大；>1 时确保 Redis 共享 jobstore 不重复调度）
    TRUSTED_PROXY_HOPS: int = 1  # 前置可信反向代理跳数（docker 部署默认单层 nginx；直连公网部署填 0）

    # ================================================= #
    # ******************* API文档配置 ****************** #
    # ================================================= #
    DEBUG: bool = True  # 调试模式
    TITLE: str = " PerfFast 🎉 "  # 文档标题
    VERSION: str = VERSION_FILE.read_text(encoding="utf-8").strip() if VERSION_FILE.exists() else "0.0.0"  # 读仓库根 VERSION，勿在 .env 重复定义
    DESCRIPTION: str = "一个基于fastapi、sqlalchemy、redis实现的轻量化框架"  # 文档描述
    SUMMARY: str = "接口汇总"  # 文档概述
    DOCS_URL: str = "/docs"  # Swagger UI路径
    REDOC_URL: str = "/redoc"  # ReDoc路径
    WEB_URL: str = "/web"  # 前端路径
    ROOT_PATH: str = "/api/v1"  # API路由前缀

    # ================================================= #
    # ******************** 日志配置 ******************** #
    # ================================================= #
    LOGGER_LEVEL: str = "DEBUG"  # 日志级别

    # ================================================= #
    # ******************** 跨域配置 ******************** #
    # ================================================= #
    PROD_CORS_ORIGINS: str = ""  # 生产环境允许的域名列表，逗号分隔，如 "https://admin.example.com,https://www.example.com"；生产留空=拒绝全部跨域请求
    CORS_STRICT_STARTUP: bool = False  # True 时「生产未配置 PROD_CORS_ORIGINS」直接启动失败（默认只告警，保持向后兼容）
    ALLOW_METHODS: list[str] = ["*"]  # 允许的HTTP方法
    ALLOW_HEADERS: list[str] = ["*"]  # 允许的请求头
    ALLOW_CREDENTIALS: bool = True  # 是否允许携带cookie
    CORS_EXPOSE_HEADERS: list[str] = ["X-Request-ID"]

    # ================================================= #
    # ******************* 登录认证配置 ****************** #
    # ================================================= #
    SECRET_KEY: str = "perffast-dev-secret-key-do-not-use-in-production"  # JWT密钥（必须通过环境变量 SECRET_KEY 设置，无默认值）
    ALGORITHM: str = "HS256"  # JWT算法
    ACCESS_TOKEN_EXPIRE_SECONDS: int = 60 * 60 * 12  # access_token过期时间(秒)12 小时
    REFRESH_TOKEN_EXPIRE_SECONDS: int = 60 * 60 * 12  # refresh_token过期时间(秒)12 小时
    TOKEN_TYPE: str = "Bearer"  # token类型（RFC 6750 标准大小写）
    TOKEN_SLIDING_EXPIRE: bool = True  # 是否启用滑动过期(用户操作时自动续期)
    SESSION_MAX_LIFETIME_SECONDS: int = 60 * 60 * 24 * 7  # 会话绝对存活上限(秒)，滑动续期不得超过该上限
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 60  # 登录限流窗口(秒)
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = 10  # 限流窗口内单 IP 最大登录尝试次数

    # ================================================= #
    #  ****************** 数据加密配置 ***************** #
    # ================================================= #
    DATA_ENCRYPTION_KEY: str | None = None  # 数据加密主密钥(建议 openssl rand -hex 32)；未配置时由 SECRET_KEY 经 HKDF 派生
    DATA_ENCRYPTION_OLD_KEYS: str = ""  # 轮换后的旧主密钥列表(逗号分隔)，仅用于解密历史数据

    # ================================================= #
    # ******************** 数据库配置 ******************* #
    # ================================================= #
    DATABASE_ECHO: bool | Literal["debug"] = False  # 是否显示SQL日志
    ECHO_POOL: bool | Literal["debug"] = False  # 是否显示连接池日志
    # 连接池按「单 worker」估算：工作台单请求顺序查询只占 1 条连接，20 并发用户约占 20 条；
    # 20 + 10 = 30 条留出后台任务余量。POOL_TIMEOUT 调短到 10s，池满时快速失败而不是挂 30s。
    POOL_SIZE: int = 20  # 连接池大小
    MAX_OVERFLOW: int = 10  # 最大溢出连接数
    POOL_TIMEOUT: int = 10  # 连接超时时间(秒)
    POOL_RECYCLE: int = 1800  # 连接回收时间(秒)
    POOL_USE_LIFO: bool = True  # 是否使用LIFO连接池
    POOL_PRE_PING: bool = True  # 是否开启连接预检
    # Redis 连接池与会话/参数缓存共用，按并发请求数估算；与数据库池解耦，
    # 避免为了让 20 并发请求拿到 Redis 连接而被迫放大数据库连接数。
    # 异步池占满即报错（不等待）：认证每请求 2~4 次短操作，一个用户加载页面会并行发出多个请求，
    # 20 并发用户 × 8 并行请求的峰值为 160，故取 200（实测 30 时并发 20 会有约 9% 请求因取不到连接而失败）。
    REDIS_POOL_SIZE: int = 200  # Redis 连接池大小
    AUTOCOMMIT: bool = False  # 是否自动提交（映射 SQLAlchemy sessionmaker(autocommit=...)）
    AUTOFLUSH: bool = False  # 是否自动刷新（映射 SQLAlchemy sessionmaker(autoflush=...)）
    AUTOFETCH: bool | None = None  # AUTOFLUSH 别名（优先级高于 AUTOFLUSH，兼容旧环境变量名）
    EXPIRE_ON_COMMIT: bool = False  # 是否在提交时过期

    # PostgreSQL/MySQL数据库连接（PostgreSQL 为默认；MySQL 保留兼容，仅在显式选择时启用）
    DATABASE_TYPE: Literal["mysql", "postgres", "sqlite"] = "postgres"
    DATABASE_HOST: str = "localhost"
    DATABASE_PORT: int = 5432
    DATABASE_USER: str = "postgres"
    DATABASE_PASSWORD: str = ""
    DATABASE_NAME: str = "perf_fast"
    # 公司库 pg_hba 要求 SSL 时置 True（异步驱动用 ssl、同步驱动用 sslmode，键名不同故分开拼装）
    DATABASE_SSL: bool = False

    # 向量检索：仅选择 postgres 时可用，关闭时不建表、不依赖 pgvector 扩展
    VECTOR_STORE_ENABLE: bool = False

    # ================================================= #
    # ******************** Redis配置 ******************* #
    # ================================================= #
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB_NAME: int = 1
    REDIS_USER: str = ""
    REDIS_PASSWORD: str = ""
    REDIS_HEALTH_CHECK_INTERVAL: int = 20  # Redis 健康检查间隔（秒，对应 async_pool 的 health_check_interval）
    REDIS_DEFAULT_CACHE_TTL: int = 86400  # RedisCURD.set() 默认 TTL（秒，24 小时）

    # ================================================= #
    # ******************** 验证码配置 ******************* #
    # ================================================= #
    CAPTCHA_ENABLE: bool = True  # 仅回环地址监听的开发实例允许关闭
    CAPTCHA_EXPIRE_SECONDS: int = 60 * 1  # 验证码过期时间(秒) 1分钟
    CAPTCHA_MIN_VERIFY_SECONDS: float = 0.2

    # ================================================= #
    # ******************** 时区配置 ******************** #
    # ================================================= #
    TIMEZONE: str = "Asia/Shanghai"  # 对外展示时区；数据库内部统一存 UTC

    # ================================================= #
    # ******************* 任务调度配置 ****************** #
    # ================================================= #
    SCHEDULER_ALLOW_CODE_EXEC: bool = False  # 是否允许定时任务执行用户提交的代码块(exec)。等同远程代码执行能力，默认关闭，仅在显式配置为 true 时启用

    # ================================================= #
    # ******************* 口令策略配置 ****************** #
    # ================================================= #
    PASSWORD_MIN_LENGTH: int = 6
    PASSWORD_MAX_LENGTH: int = 128
    PASSWORD_IMPORT_DEFAULT: str = "123456"

    # ================================================= #
    # ***************** 第三方 OAuth 登录（可选）********* #
    # ================================================= #
    OAUTH_DEFAULT_ROLE_IDS: list[int] = [2]
    OAUTH_FRONTEND_FALLBACK: str = "http://127.0.0.1:5173/login"
    OAUTH_GITHUB_CLIENT_ID: str = ""
    OAUTH_GITHUB_CLIENT_SECRET: str = ""
    OAUTH_GITEE_CLIENT_ID: str = ""
    OAUTH_GITEE_CLIENT_SECRET: str = ""
    OAUTH_WECHAT_OPEN_APP_ID: str = ""
    OAUTH_WECHAT_OPEN_APP_SECRET: str = ""
    OAUTH_QQ_APP_ID: str = ""
    OAUTH_QQ_APP_SECRET: str = ""
    OAUTH_STATE_TTL: int = 600  # OAuth state 参数过期时间（秒）
    # 生产回跳域名白名单（**不再是通配符 "*"**）：OAuth 回调域名必须命中其中之一。
    # 非生产环境通常用 localhost/容器域名登录，故默认一并放行本机与回环地址；生产可按需收敛。
    OAUTH_ALLOWED_HOSTS: list[str] = ["service.fastapiadmin.com", "*.fastapiadmin.com", "localhost", "127.0.0.1", "[::1]"]

    # ================================================= #
    # *************** 微信小程序配置（可选）************** #
    # ================================================= #
    WX_MINI_APP_ID: str = ""  # 小程序 AppID
    WX_MINI_APP_SECRET: str = ""  # 小程序 AppSecret
    WX_MINI_ACCESS_TOKEN_CACHE_TTL: int = 7000  # access_token Redis 缓存秒数（微信上限 7200，留 200s 余量）

    # ================================================= #
    # ******************* 飞书 / 数据中心 ******************* #
    # ================================================= #
    # 除数据中心「飞书多维表格」数据源的只读校验/同步外，也用于飞书 OAuth 授权登录；
    # 凭据只从环境变量读取，不写入代码、日志或数据库。
    FEISHU_APP_ID: str = ""
    FEISHU_APP_SECRET: str = ""
    # 飞书 OAuth 授权登录（默认关闭）：开启后登录页展示飞书入口，同时要求配置可信企业租户
    FEISHU_LOGIN_ENABLED: bool = False
    # 飞书开放平台登记的授权回调地址；留空时按当前请求地址推导
    FEISHU_REDIRECT_URI: str = ""
    # 可信企业租户白名单（user_info.tenant_key）；未配置或未命中时禁止飞书登录
    FEISHU_TENANT_WHITELIST: list[str] = []

    # ================================================= #
    # *************** 人员主数据同步（数仓 MySQL）*************** #
    # ================================================= #
    # 数仓只读连接；未配置凭据时同步/迁移命令给出明确报错，不影响服务启动
    USER_SYNC_DW_HOST: str = ""
    USER_SYNC_DW_PORT: int = 3306
    USER_SYNC_DW_USER: str = ""
    USER_SYNC_DW_PASSWORD: str = ""
    USER_SYNC_DW_DATABASE: str = ""
    # 定时同步默认关闭；完成权限与数据核验后再显式开启
    USER_SYNC_ENABLED: bool = False
    # 标准 5 段 cron 表达式（分 时 日 月 周），时区见 USER_SYNC_TIMEZONE
    USER_SYNC_INCREMENTAL_CRON: str = "0 * * * *"
    USER_SYNC_FULL_CRON: str = "0 2 * * *"
    USER_SYNC_TIMEZONE: str = "Asia/Shanghai"
    # 写入 sys_user 的飞书租户标识；留空时回退到 FEISHU_TENANT_WHITELIST 的唯一租户
    USER_SYNC_TENANT_KEY: str = ""
    # 数仓 staff_status 语义（当前数据分布 1=1073、2=203，业务含义待最终确认，可配置覆盖）
    USER_SYNC_ACTIVE_STAFF_STATUS: str = "1"
    USER_SYNC_RESIGNED_STAFF_STATUS: str = "2"
    # 新员工自动建号：默认关闭；开启后也仅对显式配置的范围（部门 ID 或工号）生效
    USER_SYNC_AUTO_CREATE: bool = False
    USER_SYNC_SCOPE_DEPARTMENT_IDS: list[str] = []
    USER_SYNC_SCOPE_EMPLOYEE_NOS: list[str] = []
    # 批量停用保护阈值：拟停用人数超过当前在职受管账号数的该比例时整批阻断
    USER_SYNC_MAX_DEACTIVATE_RATIO: float = 0.2
    # 拉取数仓快照的超时（秒）与有限重试次数
    USER_SYNC_TIMEOUT_SECONDS: float = 120.0
    USER_SYNC_FETCH_RETRIES: int = 2

    # ================================================= #
    # ******************* 外部 HTTP（httpx）******************* #
    # ================================================= #
    HTTPX_DEFAULT_TIMEOUT: float = 10.0  # 对外 HTTP 请求默认超时（秒）

    # ================================================= #
    # ********************* 日志配置 ******************* #
    # ================================================= #
    OPERATION_RECORD_METHOD: list[str] = [
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
        "HEAD",
        "OPTIONS",
    ]  # 需要记录的请求方法

    # ================================================= #
    # ******************* Gzip压缩配置 ******************* #
    # ================================================= #
    GZIP_MIN_SIZE: int = 1000  # 最小压缩大小(字节)
    GZIP_COMPRESS_LEVEL: int = 9  # 压缩级别(1-9)

    # ================================================= #
    # ******************* 安全中间件配置 ****************** #
    # ================================================= #

    ALLOWED_HOSTS: list[str] = ["localhost", "127.0.0.1"]  # 允许访问的主机名列表，生产部署改为自己的域名
    # 容器内健康检查走 http://localhost:8001、本地直连调试都需要 Host: localhost/127.0.0.1/[::1]；
    # 该放行范围由下面的开关控制——生产若不需要（例如健康检查改走 127.0.0.1 之外的内部域名）可置 False。
    ALLOW_LOCALHOST_HOSTS: bool = True
    LOCALHOST_HOSTS: list[str] = ["localhost", "127.0.0.1", "[::1]"]  # ALLOW_LOCALHOST_HOSTS=True 时自动并入 ALLOWED_HOSTS

    # 接口白名单（无需认证即可访问的接口路径，支持 * 开头表示前缀匹配）
    WHITE_API_LIST_PATH: list[str] = [
        "/api/v1/system/auth/login",
        "/api/v1/system/auth/token/refresh",
        "/api/v1/system/auth/captcha/get",
        "/api/v1/system/auth/captcha/slider/complete",
        "/api/v1/system/auth/logout",
        "/api/v1/system/auth/oauth/providers",
        "/api/v1/system/auth/oauth/feishu/login",
        "/api/v1/system/auth/oauth/feishu/callback",
        "/api/v1/system/auth/oauth/ticket/exchange",
        "/api/v1/system/param/info",
        "/api/v1/system/dict/info",
        "/api/v1/system/user/current/info",
        "/api/v1/system/notice/available",
        "/api/v1/monitor/health",
        "/metrics",
    ]

    # ================================================= #
    # ***************** 静态文件配置 ***************** #
    # ================================================= #
    STATIC_URL: str = "/static"  # 访问路由

    # ================================================= #
    # ***************** 动态文件配置 ***************** #
    # ================================================= #
    UPLOAD_FILE_PATH: Path = Path("static/upload")  # 上传目录
    UPLOAD_MACHINE: str = "A"  # 上传机器标识
    ALLOWED_EXTENSIONS: list[str] = [  # 允许的文件类型
        ".gif",
        ".jpg",
        ".jpeg",
        ".png",
        ".ico",
        ".svg",
        ".xls",
        ".xlsx",
    ]
    MAX_FILE_SIZE: int = 10 * 1024 * 1024  # 最大文件大小(10MB)

    # ================================================= #
    # ***************** Swagger配置 ***************** #
    # ================================================= #
    SWAGGER_CSS_URL: str = "static/swagger/swagger-ui/swagger-ui.css"
    SWAGGER_JS_URL: str = "static/swagger/swagger-ui/swagger-ui-bundle.js"
    REDOC_JS_URL: str = "static/swagger/redoc/bundles/redoc.standalone.js"
    FAVICON_URL: str = "static/image/favicon.ico"

    # ================================================= #
    # ******************* AI大模型配置 ****************** #
    # ================================================= #
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = ""
    OPENAI_BASE_URL: str = ""  # API Base URL，如 https://api.minimax.chat/v1

    AI_FAST_MODEL: str = ""
    AI_FAST_THINKING: bool | None = None
    AI_FAST_TEMPERATURE: float | None = Field(None, ge=0, le=2)
    AI_FAST_MAX_TOKENS: int | None = Field(None, gt=0)
    AI_FAST_TIMEOUT: float | None = Field(None, ge=1, le=180)

    AI_MAIN_MODEL: str = ""
    AI_MAIN_THINKING: bool | None = None
    AI_MAIN_TEMPERATURE: float | None = Field(None, ge=0, le=2)
    AI_MAIN_MAX_TOKENS: int | None = Field(None, gt=0)
    AI_MAIN_TIMEOUT: float | None = Field(None, ge=1, le=180)

    AI_FALLBACK_MODEL: str = ""
    AI_FALLBACK_THINKING: bool | None = None
    AI_FALLBACK_TEMPERATURE: float | None = Field(None, ge=0, le=2)
    AI_FALLBACK_MAX_TOKENS: int | None = Field(None, gt=0)
    AI_FALLBACK_TIMEOUT: float | None = Field(None, ge=1, le=180)

    AI_VISION_MODEL: str = ""
    AI_VISION_THINKING: bool | None = None
    AI_VISION_TEMPERATURE: float | None = Field(None, ge=0, le=2)
    AI_VISION_MAX_TOKENS: int | None = Field(None, gt=0)
    AI_VISION_TIMEOUT: float | None = Field(None, ge=1, le=180)

    @field_validator("*", mode="before")
    @classmethod
    def _normalize_model_env(cls, value, info):
        if info.field_name.startswith(("AI_FAST_", "AI_MAIN_", "AI_FALLBACK_", "AI_VISION_")) and isinstance(value, str):
            return value.strip() or ("" if info.field_name.endswith("_MODEL") else None)
        return value


    # ================================================= #
    # ************** LangGraph Agent Harness ************** #
    # ================================================= #
    AI_HARNESS_ENABLE: bool = False  # 是否启用持久任务体系（依赖 PostgreSQL Checkpoint）
    AI_HARNESS_MAX_MODEL_CALLS: int = 12  # 单任务模型调用上限
    AI_HARNESS_MAX_TOOL_CALLS: int = 24  # 单任务工具调用上限
    AI_HARNESS_MAX_STEPS: int = 24  # 单任务步骤上限
    AI_HARNESS_MAX_TOKENS: int = 64000  # 单任务 Token 上限
    AI_HARNESS_TIMEOUT_SECONDS: float = 180  # 单任务总时长上限（秒）
    AI_MODEL_ATTEMPT_TIMEOUT_SECONDS: float = 45  # 单次模型尝试超时，备用模型仍受任务剩余时间约束
    AI_HARNESS_OUTPUT_TOKENS: int = 2048  # 单次模型输出上限
    AI_HARNESS_CONTEXT_TOKENS: int = 32000  # 上下文预算上限
    AI_HARNESS_TOOL_TIMEOUT_SECONDS: float = 30  # 单次工具调用超时
    AI_HARNESS_MAX_DEPTH: int = 1  # 子 Agent 递归深度上限
    AI_HARNESS_CHECKPOINT_SCHEMA: str = "ai_agent_checkpoint"  # Checkpoint 独立 schema
    AI_HARNESS_MCP_ENABLE: bool = False  # 是否发现并接入 MCP 工具
    AI_HARNESS_MCP_CONFIG: str = ""  # MCP 服务配置文件路径；留空用内置模板
    AI_HARNESS_TOOL_MAX_CONCURRENCY: int = 4  # 工具调用并发上限
    AI_HARNESS_EVIDENCE_TTL_SECONDS: int = 300  # 证据有效期；过期恢复时重新查询
    AI_HARNESS_REPAIR_MAX_ATTEMPTS: int = 2  # 暂时性失败单步骤最大尝试次数（含首次执行）
    AI_HARNESS_SKILL_MAX_CHARS: int = 4000  # 单轮加载的 Skill 正文总预算，超出即停止注入

    # ================================================= #
    # ******************* AI Agent 运行时 **************** #
    # ================================================= #
    AI_AGENT_MAX_HISTORY_MESSAGES: int = 20  # 单轮注入的历史消息上限（user/assistant）
    AI_AGENT_WORKER_ENABLE: bool = True  # AI_HARNESS_ENABLE 开启时是否启动常驻任务 worker
    AI_AGENT_WORKER_CONCURRENCY: int = 3  # worker 同时执行的任务上限（有界并发，防止拖垮业务接口）
    AI_AGENT_SYSTEM_PROMPT_CODE: str = "agent.system"  # 系统提示词模板编码（scene=agent）
    AI_AGENT_MAX_CONCURRENCY: int = 4  # 同时进行的流式对话上限，排队超时返回繁忙提示
    AI_AGENT_QUEUE_TIMEOUT_SECONDS: float = 20  # 排队等待并发名额的最长时间
    AI_AGENT_HEARTBEAT_SECONDS: float = 15  # 流式空闲心跳间隔，防止代理断开长连接
    AI_AGENT_SESSION_LOCK_SECONDS: int = 600  # 会话执行锁有效期；需大于单轮总时长上限，进程崩溃后自动过期
    AI_AGENT_STREAM_QUEUE_SIZE: int = 100  # 流式事件队列容量；满时优先丢弃最旧的过程事件，保留正文

    # ================================================= #
    # ******************* AI 组织记忆 ******************* #
    # ================================================= #
    AI_MEMORY_ENABLE: bool = True  # 记忆总开关；关闭时不提取、不检索、不注入
    AI_MEMORY_VECTOR_ENABLE: bool = False  # 语义检索开关；开启后会调用 Embedding 并对已确认记忆建向量
    AI_MEMORY_RETRIEVE_LIMIT: int = 5  # 单轮注入的记忆条数上限
    AI_MEMORY_CONTEXT_MAX_CHARS: int = 1200  # 单轮记忆注入的字符预算
    AI_MEMORY_CANDIDATE_MAX_CHARS: int = 500  # 单条候选记忆的正文上限
    AI_MEMORY_RETENTION_DAYS: int = 365  # 默认有效期（天）；0 表示长期有效

    # ================================================= #
    # ***************** 指标库智能治理 ****************** #
    # ================================================= #
    # 语义相似度阈值：P6 只做可配置化，未用人工标注样本校准，仍按「辅助建议」使用。
    INDEX_SEMANTIC_RECALL_THRESHOLD: float = 0.5  # 语义召回下限，低于该值不进入候选
    INDEX_SEMANTIC_RELATED_THRESHOLD: float = 0.55  # 可能相关下限
    INDEX_SEMANTIC_HIGH_THRESHOLD: float = 0.8  # 高度相似下限
    INDEX_SEMANTIC_DUPLICATE_THRESHOLD: float = 0.72  # 语义查重阈值（进入查重结果的最小相似度）
    INDEX_SEARCH_CANDIDATE_LIMIT: int = 500  # 单次语义检索的结构化候选上限（超出时按相关度截断并告警）
    # 推荐排序权重（逗号分隔 key=value）：可配置、可解释，不冒充「已验证的最优权重」。
    INDEX_RECOMMEND_WEIGHTS: str = (
        "base=0.2,keyword=1,dept=2,history=1.5,strategy=2,semantic=5,profile=2.5,memory=1.5,knowledge=1,gap=1"
    )
    INDEX_RECOMMEND_CONTEXT_ENABLE: bool = True  # 推荐是否读取档案/记忆/制度条款（关闭后只用业务数据）
    # 健康度：规则版本与扣分权重固定、可追溯；不在工具或模型里临时调参。
    INDEX_HEALTH_RULE_VERSION: str = "index-health/v1"
    # 七个治理维度的权重（逗号分隔 key=value）；缺失的维度回落到代码内默认权重。
    INDEX_HEALTH_WEIGHTS: str = (
        "completeness=0.20,standardization=0.15,consistency=0.15,duplication=0.15,"
        "activity=0.15,lifecycle=0.10,relation=0.10"
    )
    INDEX_HEALTH_FAIL_PENALTY: int = 20  # 每个未通过规则扣分
    INDEX_HEALTH_WARN_PENALTY: int = 8  # 每个提示规则扣分
    INDEX_HEALTH_BATCH_MAX: int = 200  # 单次批量诊断的指标上限
    INDEX_HEALTH_BATCH_INLINE_MAX: int = 50  # 不超过该数量时同步返回，超过时走持久任务队列
    INDEX_HEALTH_BATCH_CONCURRENCY: int = 4  # 批量诊断的分段并发上限（每段一条批量 SQL）

    # ================================================= #
    # ***************** 经营合约 AI（P7） ***************** #
    # ================================================= #
    CONTRACT_DOC_MAX_MB: int = 20  # 合约文档上传大小上限（MB）
    CONTRACT_DOC_INLINE_MAX_MB: int = 5  # 小于等于该体积直接解析，超过走持久任务
    CONTRACT_DOC_MAX_PAGES: int = 200  # PDF 最大解析页数
    CONTRACT_DOC_TIMEOUT_SECONDS: float = 120  # 单份文档解析超时（线程池内执行）
    CONTRACT_DOC_PARSER: str = "light"  # light=pypdf/openpyxl；docling=可选重型解析器
    CONTRACT_AI_BRIEF_TIMEOUT_SECONDS: float = 60  # 审核简报单次模型调用超时

    # ================================================= #
    # ***************** 经营合约评价 AI（P8） ************* #
    # ================================================= #
    EVALUATION_AI_BATCH_MAX: int = 200  # 单次批量自评的指标上限
    EVALUATION_AI_BATCH_INLINE_MAX: int = 50  # 不超过该数量时同步返回，超过时走持久任务
    EVALUATION_AI_BRIEF_TIMEOUT_SECONDS: float = 60  # 评价语义审查/润色单次模型调用超时

    # ================================================= #
    # *************** 智析与智数 AI（P9） ***************** #
    # ================================================= #
    ANALYTICS_AI_TREND_PERIODS: int = 4  # 趋势/对比最多回溯的考核周期数（含当前周期）
    ANALYTICS_AI_MAX_ROWS: int = 200  # 单次分析返回的明细行上限
    AI_TRANSLATION_CACHE_TTL_SECONDS: int = 300
    AI_TRANSLATION_CACHE_SIZE: int = 256
    ANALYTICS_AI_REPORT_CACHE_TTL_SECONDS: int = 300  # 报告结果缓存有效期（按身份/范围/数据版本隔离）
    ANALYTICS_AI_REPORT_CACHE_SIZE: int = 64  # 报告缓存条数上限（进程内，超出按时间淘汰）
    ANALYTICS_AI_REPORT_TIMEOUT_SECONDS: float = 60  # 报告语义润色单次模型调用超时
    ANALYTICS_AI_SELF_REVIEW_DIFF_THRESHOLD: float = 5  # 自评与最终分差异提示阈值（辅助分析参数）
    ANALYTICS_AI_DECLINE_THRESHOLD: float = 2  # 得分下降提示阈值（辅助分析参数）

    # ================================================= #
    # ******************* RAG 向量检索 ******************* #
    # ================================================= #
    # 总开关复用 VECTOR_STORE_ENABLE：关闭时不建向量表、不要求 pgvector
    RAG_EMBEDDING_MODEL: str = "text-embedding-3-small"  # 嵌入模型标识
    RAG_EMBEDDING_DIM: int = 1536  # 向量维度，必须与表结构一致
    RAG_EMBEDDING_BASE_URL: str = ""  # 留空复用 OPENAI_BASE_URL
    RAG_EMBEDDING_API_KEY: str = ""  # 留空复用 OPENAI_API_KEY
    RAG_EMBEDDING_BATCH_SIZE: int = 10  # 单次嵌入请求的文本条数
    RAG_EMBEDDING_TIMEOUT_SECONDS: float = 20  # 单次检索/入库的嵌入调用超时（受任务预算约束）
    RAG_TOP_K: int = 5  # 默认召回条数
    RAG_CHUNK_SIZE: int = 800  # 子块目标字符数
    RAG_CHUNK_OVERLAP: int = 100  # 子块重叠字符数
    RAG_PARENT_CHUNK_SIZE: int = 2400  # 父块目标字符数
    RAG_TENANT_ID: str = "default"  # 默认租户/项目隔离标识

    # ================================================= #
    # ******************* 制度知识库 ******************* #
    # ================================================= #
    KNOWLEDGE_ENABLE: bool = True  # 制度知识库总开关；关闭时检索直接返回未启用
    KNOWLEDGE_TENANT_ID: str = "knowledge"  # 知识库向量租户标识（与指标语义库分开）
    KNOWLEDGE_DOC_MAX_MB: int = 30  # 单份制度文档上传大小上限（MB）
    KNOWLEDGE_DOC_INLINE_MAX_MB: int = 5  # 不超过该体积同步解析入库，超过走持久任务
    KNOWLEDGE_DOC_MAX_PAGES: int = 300  # PDF 最大解析页数
    KNOWLEDGE_DOC_TIMEOUT_SECONDS: float = 180  # 单份文档解析+入库总超时
    KNOWLEDGE_DOC_PARSER: str = "light"  # light=pypdf/openpyxl；docling=可选重型解析器
    KNOWLEDGE_DOC_SCAN_LIMIT: int = 1000  # 单次权限过滤扫描的文档上限（按更新时间倒序）
    KNOWLEDGE_TOP_K: int = 5  # 默认召回条款数
    KNOWLEDGE_CANDIDATE_LIMIT: int = 300  # 关键词预筛后参与打分的候选条款上限
    KNOWLEDGE_CONTEXT_MAX_CHARS: int = 4000  # 注入回答的制度原文总字符预算
    KNOWLEDGE_VECTOR_ENABLE: bool = True  # 是否建/用稠密向量；关闭或服务不可用时只用关键词
    KNOWLEDGE_EMBEDDING_RESTRICTED: bool = False  # restricted 文档是否允许送外部 Embedding 服务
    # 图片解析：OCR 本地执行，视觉模型会把图片发送到外部服务，必须显式开启才生效。
    KNOWLEDGE_OCR_ENABLE: bool = False  # 是否启用本地 OCR（依赖 pytesseract + tesseract 可执行文件）
    KNOWLEDGE_VISION_ENABLE: bool = False  # 是否允许把图片发送给视觉模型（需显式授权外部传输）
    KNOWLEDGE_VISION_MODEL: str = ""  # 视觉模型名；留空复用 OPENAI_MODEL
    KNOWLEDGE_VISION_TIMEOUT_SECONDS: float = 60  # 单张图片视觉解析超时

    @model_validator(mode="after")
    def _merge_localhost_hosts(self) -> "Settings":
        """按开关把 localhost/回环地址并入 ALLOWED_HOSTS。

        健康检查与本地联调需要 ``Host: localhost``；把它们做成可配置项（而不是无条件写死），
        生产可以用 ``ALLOW_LOCALHOST_HOSTS=False`` 收敛 Host 头校验范围。

        返回:
        - Settings: 自身（pydantic after-validator 约定）。
        """
        if self.ALLOW_LOCALHOST_HOSTS:
            for host in self.LOCALHOST_HOSTS:
                if host not in self.ALLOWED_HOSTS:
                    self.ALLOWED_HOSTS.append(host)
        return self

    # ================================================= #
    # ******************* 动态配置 ******************* #
    # ================================================= #
    @property
    def captcha_required(self) -> bool:
        """生产和非回环监听始终要求验证码。"""
        return (
            self.CAPTCHA_ENABLE
            or self.ENVIRONMENT != EnvironmentEnum.DEV
            or self.SERVER_HOST not in {"localhost", "127.0.0.1", "::1"}
        )

    @property
    def ALLOW_ORIGINS(self) -> list[str]:
        """根据环境动态返回 CORS 允许的域名列表。

        安全默认（见 backend/audit-security.md S9）：
        - 非生产环境：返回 ``["*"]``，保留本地联调便利；
        - 生产环境：只接受**显式配置**的域名清单。未配置、或清单里只有通配符 ``"*"`` 时返回空列表
          （空列表 = 不下发任何跨域许可响应头；同源部署的 Web 端不受影响），并打 warning 提示运维配置。
          历史行为是"未配置就回落 ``["*"]``"，叠加 ``ALLOW_CREDENTIALS=True`` 等价于允许任意站点
          带凭据跨域访问。
        """
        if self.ENVIRONMENT != EnvironmentEnum.PROD:
            return ["*"]

        origins = [origin.strip() for origin in (self.PROD_CORS_ORIGINS or "").split(",") if origin.strip()]
        if "*" in origins:
            origins = [origin for origin in origins if origin != "*"]
            self._warn_insecure_cors(
                "生产环境 CORS 不允许通配符 '*'（与 ALLOW_CREDENTIALS=True 组合会放行任意站点带凭据跨域），已忽略该值；请显式配置 PROD_CORS_ORIGINS",
            )
        if not origins:
            message = "生产环境未显式配置 PROD_CORS_ORIGINS，已按安全默认拒绝全部跨域请求（同源部署不受影响）；如需跨域请在 .env.prod 中配置 PROD_CORS_ORIGINS"
            if self.CORS_STRICT_STARTUP:
                # 严格模式：宁可启动失败，也不要带着"跨域被全量拒绝"的隐性配置上线
                raise RuntimeError(f"CORS_STRICT_STARTUP=True 且 {message}")
            self._warn_insecure_cors(message)
        return origins

    @staticmethod
    def _warn_insecure_cors(message: str) -> None:
        """输出安全告警（日志不可用时静默，绝不影响配置读取）。

        参数:
        - message (str): 告警内容。

        返回:
        - None
        """
        # 延迟导入：app.core.logger 会反向 import 本模块，模块级导入会形成循环依赖
        try:
            from app.core.logger import logger

            logger.warning(message)
        except Exception:  # noqa: BLE001 - 告警失败不得影响配置读取
            pass

    # ================================================= #
    @property
    def REDIS_URI(self) -> str:
        """构建 Redis 连接 URI（供 slowapi / 其他模块复用）。"""
        return build_redis_url(
            username=self.REDIS_USER,
            password=self.REDIS_PASSWORD,
            host=self.REDIS_HOST,
            port=self.REDIS_PORT,
            db=self.REDIS_DB_NAME,
        )

    @property
    def MIDDLEWARE_LIST(self) -> list[str | None]:
        MIDDLEWARES: list[str | None] = [
            "app.core.middlewares.CustomHTTPSRedirectMiddleware" if self.ENVIRONMENT == EnvironmentEnum.PROD else None,
            "app.core.middlewares.CustomTrustedHostMiddleware" if self.ENVIRONMENT == EnvironmentEnum.PROD else None,
            "app.core.middlewares.CustomCORSMiddleware",
            "app.core.middlewares.RequestLogMiddleware",
            "app.core.middlewares.CustomGZipMiddleware",
            "app.core.middlewares.LocaleMiddleware",
            "app.core.middlewares.CorrelationIdMiddleware",  # 请求上下文
        ]
        return MIDDLEWARES

    @property
    def ASYNC_DB_URI(self) -> str:
        if self.DATABASE_TYPE not in ("mysql", "postgres", "sqlite"):
            raise ValueError(f"数据库驱动不支持: {self.DATABASE_TYPE}, 异步数据库请选择 mysql、postgres、sqlite")
        db_connect: str = ""
        if self.DATABASE_TYPE == "mysql":
            db_connect = build_sqlalchemy_url(
                "mysql+aiomysql",
                username=self.DATABASE_USER,
                password=self.DATABASE_PASSWORD,
                host=self.DATABASE_HOST,
                port=self.DATABASE_PORT,
                database=self.DATABASE_NAME,
                query={"charset": "utf8mb4"},
            )
        elif self.DATABASE_TYPE == "postgres":
            db_connect = build_sqlalchemy_url(
                "postgresql+asyncpg",
                username=self.DATABASE_USER,
                password=self.DATABASE_PASSWORD,
                host=self.DATABASE_HOST,
                port=self.DATABASE_PORT,
                database=self.DATABASE_NAME,
                query={"ssl": "require"} if self.DATABASE_SSL else None,
            )
        else:
            name = self.DATABASE_NAME if self.DATABASE_NAME.endswith(".db") else f"{self.DATABASE_NAME}.db"
            db_connect = f"sqlite+aiosqlite:///{name}"
        return db_connect

    @property
    def DB_URI(self) -> str:
        if self.DATABASE_TYPE not in ("mysql", "postgres", "sqlite"):
            raise ValueError(f"数据库驱动不支持: {self.DATABASE_TYPE}, 同步数据库请选择 mysql、postgres、sqlite")
        db_connect: str = ""
        if self.DATABASE_TYPE == "mysql":
            db_connect = build_sqlalchemy_url(
                "mysql+pymysql",
                username=self.DATABASE_USER,
                password=self.DATABASE_PASSWORD,
                host=self.DATABASE_HOST,
                port=self.DATABASE_PORT,
                database=self.DATABASE_NAME,
                query={"charset": "utf8mb4"},
            )
        elif self.DATABASE_TYPE == "postgres":
            db_connect = build_sqlalchemy_url(
                "postgresql+psycopg",
                username=self.DATABASE_USER,
                password=self.DATABASE_PASSWORD,
                host=self.DATABASE_HOST,
                port=self.DATABASE_PORT,
                database=self.DATABASE_NAME,
                query={"sslmode": "require"} if self.DATABASE_SSL else None,
            )
        else:
            name = self.DATABASE_NAME if self.DATABASE_NAME.endswith(".db") else f"{self.DATABASE_NAME}.db"
            db_connect = f"sqlite:///{name}"
        return db_connect

    @property
    def FASTAPI_CONFIG(self) -> dict[str, Any]:
        return {
            "debug": self.DEBUG,
            "title": self.TITLE,
            "version": self.VERSION,
            "description": self.DESCRIPTION,
            "summary": self.SUMMARY,
            "docs_url": None,
            "redoc_url": None,
            "root_path": self.ROOT_PATH,
            "responses": {
                200: {"description": "成功"},
                400: {"description": "请求参数错误"},
                401: {"description": "未认证"},
                403: {"description": "未授权"},
                404: {"description": "资源不存在"},
                422: {"description": "请求参数验证错误"},
                500: {"description": "服务器内部错误"},
            },
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(_env_file=ENV_DIR / f".env.{os.getenv('ENVIRONMENT', 'dev')}")  # pyright: ignore[reportCallIssue]


settings = get_settings()
