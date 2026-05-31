"""
Configuration loading, validation, and migration.

配置加载、校验与迁移管理。

该模块定义了应用中所有配置项的数据结构（使用 dataclass），
提供从 JSON 配置文件加载、校验版本号、自动迁移旧配置以及
保存回磁盘的完整流程。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Optional

from fuckzhs.utils.helpers import get_real_path

# 当前配置的版本号。每当配置结构发生变化时更新此值，
# _migrate() 函数根据该值判断是否需要执行迁移操作。
DEFAULT_CONFIG_VERSION = "1.4.0"

# ── data class ───────────────────────────────────────────────────────────────


@dataclass
class QRConfig:
    """二维码登录相关配置"""
    show_in_terminal: bool | None = None  # 是否在终端内直接显示二维码（图片模式）
    ensure_unicode: bool = False          # 是否确保二维码输出使用 Unicode 字符（而非 ASCII）


@dataclass
class PushPlusConfig:
    """PushPlus 推送服务配置。

    PushPlus 是一个第三方消息推送平台，支持将消息推送到微信等渠道。
    """
    enable: bool = False  # 是否启用 PushPlus 推送
    token: str = ""       # PushPlus 的用户令牌


@dataclass
class BarkConfig:
    """Bark 推送服务配置。

    Bark 是一款 iOS 端的消息推送工具，通过 HTTP 请求向 iPhone 发送推送通知。
    """
    enable: bool = False                                    # 是否启用 Bark 推送
    token: str = "https://example.com/xxxxxxxxx"            # Bark 推送地址（一般为自定义 URL，包含密钥信息）


@dataclass
class OpenAIConfig:
    """OpenAI API 配置。

    用于调用 OpenAI 兼容接口的大语言模型（如 GPT-4o）来辅助处理课程内容。
    支持任意兼容 OpenAI API 格式的第三方服务。
    """
    api_base: str = "https://api.openai.com/v1"  # API 基础地址（可替换为代理或兼容服务地址）
    api_key: str = "sk-"                          # API 密钥
    model_name: str = "gpt-4o"                    # 使用的模型名称


@dataclass
class MoonShotConfig:
    """月之暗面（Moonshot / Kimi）API 配置。

    用于调用 Moonshot（Kimi）大模型来处理课件 PDF/PPT 文件的内容提取与分析。
    """
    base_url: str = "https://api.moonshot.cn/v1"  # API 基础地址
    api_key: str = "sk-"                           # API 密钥
    delete_after_convert: bool = True              # 转换完成后是否删除临时文件（节省存储空间）


@dataclass
class PptProcessingConfig:
    """PPT 课件处理配置。

    控制是否将课件内容提供给 AI 模型进行分析，以及使用哪个 AI 服务来执行分析。
    """
    provide_to_ai: bool = False                         # 是否将 PPT 内容发送给 AI 进行解析
    moon_shot: MoonShotConfig = field(default_factory=MoonShotConfig)  # Moonshot 子配置


@dataclass
class AIConfig:
    """AI 功能总配置。

    控制应用中所有 AI 相关功能的启用状态和具体参数。
    """
    enabled: bool = True                                                     # AI 功能总开关
    use_zhidao_ai: bool = True                                               # 是否使用智慧树平台自带的 AI 接口
    openai: OpenAIConfig = field(default_factory=OpenAIConfig)               # OpenAI 兼容 API 的子配置
    ppt_processing: PptProcessingConfig = field(default_factory=PptProcessingConfig)  # PPT 课件处理的子配置
    use_stream: bool = True                                                  # 是否使用流式（SSE）输出方式


@dataclass
class AppConfig:
    """All application configuration with defaults.

    全局应用配置 —— 汇总所有子配置项并提供合理的默认值。

    该 dataclass 作为整个应用配置的统一入口，通过 load_config() 加载后，
    项目中任何模块都可以通过读取其中的字段来获取配置值。
    """
    username: str = ""                                 # 智慧树平台登录用户名
    password: str = ""                                 # 智慧树平台登录密码
    qrlogin: bool = True                               # 是否使用二维码扫描登录（否则使用账号密码登录）
    save_cookies: bool = True                          # 是否在本地持久化保存 Cookie（避免每次重新登录）
    proxies: dict[str, str] = field(default_factory=dict)  # HTTP/HTTPS 代理配置
    log_level: str = "INFO"                            # 日志级别（DEBUG / INFO / WARNING / ERROR / CRITICAL）
    tree_view: bool = True                             # 是否在终端中以树形结构展示课程/章节信息
    progressbar_view: bool = True                      # 是否显示操作进度条
    speed: float = 1.5                                   # 刷课速度倍率（2 = 快一倍）
    qr_extra: QRConfig = field(default_factory=QRConfig)        # 二维码登录的额外配置项
    image_path: str = ""                                          # 验证码等图片的保存路径
    pushplus: PushPlusConfig = field(default_factory=PushPlusConfig)  # PushPlus 推送配置
    bark: BarkConfig = field(default_factory=BarkConfig)                # Bark 推送配置
    config_version: str = DEFAULT_CONFIG_VERSION                        # 配置文件版本号
    ai: AIConfig = field(default_factory=AIConfig)                      # AI 功能配置


# ── default (raw) dict ───────────────────────────────────────────────────────

# 原始配置默认值（字典形式），与 AppConfig dataclass 保持同步。
# 使用字典而非 dataclass 的原因：JSON 的序列化/反序列化对字典操作更直接，
# 而且字典能容纳新旧版本的字段差异，便于版本迁移时合并。
DEFAULT_CONFIG_RAW: dict[str, Any] = {
    "username": "",
    "password": "",
    "qrlogin": True,
    "save_cookies": True,
    "proxies": {},
    "logLevel": "INFO",
    "tree_view": True,
    "progressbar_view": True,
    "speed": 1.5,
    "qr_extra": {"show_in_terminal": None, "ensure_unicode": False},
    "image_path": "",
    "pushplus": {"enable": False, "token": ""},
    "bark": {"enable": False, "token": "https://example.com/xxxxxxxxx"},
    "config_version": DEFAULT_CONFIG_VERSION,
    "ai": {
        "enabled": True,
        "use_zhidao_ai": True,
        "openai": {
            "api_base": "https://api.openai.com/v1",
            "api_key": "sk-",
            "model_name": "gpt-4o",
        },
        "ppt_processing": {
            "provide_to_ai": False,
            "moonShot": {
                "base_url": "https://api.moonshot.cn/v1",
                "api_key": "sk-",
                "delete_after_convert": True,
            },
        },
        "use_stream": True,
    },
}


# ── version helpers ──────────────────────────────────────────────────────────


def _version_cmp(v1: str, v2: str) -> int:
    """Compare two dotted version strings. Returns <0 / 0 / >0.

    比较两个点分版本号字符串。返回负数 / 零 / 正数，分别对应 v1 < v2 / v1 == v2 / v1 > v2。

    将版本号按小数点拆分为整数列表后逐位比较。
    这是实现配置版本自动迁移的核心辅助函数——只有准确比较版本号，
    才能正确判断哪些迁移步骤需要执行。
    """
    parts1 = [int(x) for x in v1.split(".")]
    parts2 = [int(x) for x in v2.split(".")]
    for a, b in zip(parts1, parts2):
        d = a - b
        if d:
            return d
    return len(parts1) - len(parts2)


def _migrate(raw: dict[str, Any]) -> dict[str, Any]:
    """Migrate older config dicts to the latest schema *in-place*.

    将旧版本的配置字典原地迁移到最新模式。

    随着应用迭代，配置结构可能发生变化（新增字段、字段重命名、删除旧字段等）。
    该函数通过检查配置文件中的 ``config_version``，判断是否需要进行迁移。
    对于低于当前版本的配置，逐版本执行对应的迁移操作，确保旧配置文件
    能被新版应用正确读取，不会因缺少字段而崩溃。

    迁移策略：
    - 有明确迁移逻辑的版本（如 v1.0.1、v1.3.0），执行特定的字段转换
    - 其余版本采用通用合并策略：以默认值为基础，用旧配置值覆盖，
      确保新增字段始终有合理的默认值
    """
    current = raw.get("config_version", "1.0.0")
    if _version_cmp(current, DEFAULT_CONFIG_VERSION) >= 0:
        return raw  # 已经是最新版本，无需迁移

    defaults = dict(DEFAULT_CONFIG_RAW)

    # 迁移到 1.0.1：移除已废弃的顶层 qr_extra 字段
    # 在旧版本中 qr_extra 的字段直接嵌在顶层，后来改为嵌套 QRConfig 对象
    if _version_cmp(current, "1.0.1") < 0:
        raw.pop("qr_extra", None)

    # 迁移到 1.3.0：将顶层 "push" 字段迁移到嵌套的 "pushplus" 对象中
    # 配置结构重构，将推送配置统一归入 pushplus 子对象
    if _version_cmp(current, "1.3.0") < 0:
        pushplus = raw.pop("push", {})
        defaults["pushplus"].update(pushplus)

    # 通用合并：以默认值为底，用旧配置的值覆盖
    # 这种方式的优势在于：即使新增了配置项，旧配置也能获得默认值
    raw.pop("config_version", None)  # 移除旧版本号，后续会写入最新版本号
    merged = dict(defaults)
    merged.update(raw)
    merged["config_version"] = DEFAULT_CONFIG_VERSION
    return merged


# ── load / save ──────────────────────────────────────────────────────────────


def load_config(path: str | None = None) -> AppConfig:
    """Load config from *path* (default: ``config.json`` beside the project root).

    从指定路径（或项目根目录下的默认路径）加载配置文件。

    Creates a default config file if none exists.

    工作流程：
    1. 如果配置文件已存在 → 读取 JSON 内容 → 执行版本迁移
    2. 如果配置文件不存在 → 使用默认配置创建一个新文件
    3. 无论哪种情况，都将配置写回磁盘（确保文件格式始终统一为最新版本）
    4. 将字典格式的配置转换为 AppConfig dataclass 实例供应用使用

    Args:
        path: 配置文件路径。为 None 时自动定位到项目根目录下的 config.json。

    Returns:
        填充了所有配置项的 AppConfig dataclass 实例。
    """
    path = path or get_real_path("config.json")

    if os.path.isfile(path):
        with open(path, "r", encoding="UTF-8") as f:
            raw: dict[str, Any] = json.load(f)
        raw = _migrate(raw)
    else:
        raw = dict(DEFAULT_CONFIG_RAW)
        with open(path, "w", encoding="UTF-8") as f:
            json.dump(raw, f, indent=4)

    # ── 将（迁移后的）配置写回磁盘，使配置文件始终保持最新格式 ──
    # 这一步确保用户下次手动编辑时看到的是最新结构
    with open(path, "w", encoding="UTF-8") as f:
        json.dump(raw, f, indent=4)

    return _from_raw(raw)


def _from_raw(raw: dict[str, Any]) -> AppConfig:
    """Convert a raw dict (from JSON) to an ``AppConfig`` dataclass.

    将从 JSON 文件解析出的原始字典安全地转换为 AppConfig dataclass 实例。

    由于 JSON 文件可能缺失某些字段或类型不匹配（JSON 没有类型保证），
    因此每个字段都用 ``.get()`` 加默认值的方式进行安全提取，并显式转换类型。

    注意事项：
    - ``{} or {}`` 这种写法可处理 ``get()`` 返回 None 的情况，
      避免 ``None.get()`` 导致 AttributeError
    - 所有字段均进行类型转换（str()、bool()），抵御 JSON 中的非预期类型
    """
    qr_raw = raw.get("qr_extra", {}) or {}
    pp_raw = raw.get("pushplus", {}) or {}
    bk_raw = raw.get("bark", {}) or {}
    ai_raw = raw.get("ai", {}) or {}
    oa_raw = ai_raw.get("openai", {}) or {}
    ppt_raw = ai_raw.get("ppt_processing", {}) or {}
    ms_raw = ppt_raw.get("moonShot", {}) or {}

    return AppConfig(
        username=str(raw.get("username", "")),
        password=str(raw.get("password", "")),
        qrlogin=bool(raw.get("qrlogin", True)),
        save_cookies=bool(raw.get("save_cookies", True)),
        proxies=raw.get("proxies", {}),
        log_level=str(raw.get("logLevel", "INFO")),
        tree_view=bool(raw.get("tree_view", True)),
        progressbar_view=bool(raw.get("progressbar_view", True)),
        speed=float(raw.get("speed", 1.5)),
        qr_extra=QRConfig(
            show_in_terminal=qr_raw.get("show_in_terminal"),
            ensure_unicode=bool(qr_raw.get("ensure_unicode", False)),
        ),
        image_path=str(raw.get("image_path", "")),
        pushplus=PushPlusConfig(
            enable=bool(pp_raw.get("enable", False)),
            token=str(pp_raw.get("token", "")),
        ),
        bark=BarkConfig(
            enable=bool(bk_raw.get("enable", False)),
            token=str(bk_raw.get("token", "")),
        ),
        config_version=str(raw.get("config_version", DEFAULT_CONFIG_VERSION)),
        ai=AIConfig(
            enabled=bool(ai_raw.get("enabled", True)),
            use_zhidao_ai=bool(ai_raw.get("use_zhidao_ai", True)),
            openai=OpenAIConfig(
                api_base=str(oa_raw.get("api_base", "https://api.openai.com/v1")),
                api_key=str(oa_raw.get("api_key", "")),
                model_name=str(oa_raw.get("model_name", "gpt-4o")),
            ),
            ppt_processing=PptProcessingConfig(
                provide_to_ai=bool(ppt_raw.get("provide_to_ai", False)),
                moon_shot=MoonShotConfig(
                    base_url=str(ms_raw.get("base_url", "https://api.moonshot.cn/v1")),
                    api_key=str(ms_raw.get("api_key", "")),
                    delete_after_convert=bool(ms_raw.get("delete_after_convert", True)),
                ),
            ),
            use_stream=bool(ai_raw.get("use_stream", True)),
        ),
    )
