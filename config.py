"""配置管理：provider 切换 + 密钥安全。

设计原则：
- 密钥只从环境变量或本地 config.json 读取，绝不写进代码、日志或仓库。
- 前端展示一律脱敏。
- 三种模型来源：offline（离线兜底）/ openai（OpenAI 兼容 API，含本地中转）/ ollama（本地模型）。
"""
import json
import os

import paths

CONFIG_PATH = os.path.join(paths.data_dir(), "config.json")

DEFAULTS = {
    "provider": "offline",          # offline | openai | ollama
    "base_url": "https://api.deepseek.com/v1",
    "api_key": "",                  # 建议用环境变量 OPEN_TUTOR_API_KEY
    "model": "deepseek-chat",
    "temperature": 0.7,
    "timeout": 60,
    "ollama_base_url": "http://127.0.0.1:11434",
    "ollama_model": "qwen2.5",
    # 订阅账号直连（复用网页版登录态与会员额度）
    "subscription": "chatgpt",      # chatgpt | claude | gemini
    "chatgpt_token": "",            # chatgpt.com 的 access token
    "claude_session": "",           # claude.ai 的 sessionKey cookie
    "gemini_cookies": "",           # gemini.google.com 的 Cookie 串
    "subscription_model": "",       # 留空用默认；接口变了也可在这里改
    "subscription_base": "",        # 留空用官方域名；可填自定义端点
}

PROVIDERS = ("offline", "openai", "ollama", "subscription")
SUBSCRIPTION_KINDS = ("chatgpt", "claude", "gemini")


def _load_file():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def get_config():
    """环境变量优先于本地文件；密钥优先取 OPEN_TUTOR_API_KEY。"""
    cfg = dict(DEFAULTS)
    cfg.update(_load_file())
    env_key = os.environ.get("OPEN_TUTOR_API_KEY")
    if env_key:
        cfg["api_key"] = env_key
    env_provider = os.environ.get("OPEN_TUTOR_PROVIDER")
    if env_provider:
        cfg["provider"] = env_provider
    if cfg["provider"] not in PROVIDERS:
        cfg["provider"] = "offline"
    return cfg


def save_config(patch):
    """合并写入本地 config.json。传 api_key 为空字符串表示保留原值。"""
    cfg = get_config()
    for key in DEFAULTS:
        if key in patch and patch[key] not in (None, ""):
            cfg[key] = patch[key]
        elif key in patch and patch[key] == "" and key != "api_key":
            cfg[key] = ""
    if cfg["provider"] not in PROVIDERS:
        cfg["provider"] = "offline"
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return cfg


def public_config():
    """给前端的配置，所有密钥/凭据脱敏。"""
    cfg = get_config()

    def mask(field, flag):
        v = cfg.get(field, "")
        if v:
            cfg[field] = v[:4] + "*" * max(0, min(len(v) - 8, 12)) + v[-4:]
            cfg[flag] = True
        else:
            cfg[field] = ""
            cfg[flag] = False

    mask("api_key", "api_key_set")
    mask("chatgpt_token", "chatgpt_token_set")
    mask("claude_session", "claude_session_set")
    mask("gemini_cookies", "gemini_cookies_set")
    return cfg
