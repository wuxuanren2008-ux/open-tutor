"""订阅账号直连：复用你已付费的 ChatGPT / Gemini / Claude 网页版登录态来驱动导学。

为什么要走网页登录态：
  ChatGPT Plus / Gemini Advanced / Claude Pro 这类订阅额度官方不开放给标准 API
  （订阅和 API 是两套计费）。要复用已付的会员额度，只能用你浏览器里的登录凭据
  调用各产品的网页内部接口。这些接口非官方、会变动，所以：
  1. URL / 模型名都可在「高级」里改，接口变了不用改代码；
  2. 提供「连接测试」，连不通会给出可操作的错误提示；
  3. 凭据只存本机 data/config.json，前端脱敏显示，绝不打印到日志。

统一接口：provider.chat(messages) -> str；provider.test() -> (bool, note)。
"""
import json
import re
import urllib.error
import urllib.request
import uuid

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def _safe_error(err):
    """清洗错误：去掉 URL/头里可能的凭据，只留状态码或简短原因。"""
    text = str(err)
    if "HTTP Error" in text:
        m = re.search(r"HTTP Error (\d+)", text)
        if m:
            code = m.group(1)
            hint = {"401": "登录已过期，请重新获取凭据",
                    "403": "被拒绝，可能缺少权限或风控",
                    "429": "请求太频繁或额度受限",
                    "500": "服务端错误，稍后重试"}.get(code, "")
            return "HTTP %s%s" % (code, ("，" + hint) if hint else "")
    return text[:120]


def _request(url, data=None, headers=None, timeout=90, raw=False):
    h = {"User-Agent": UA, "Accept": "text/event-stream, application/json, */*"}
    if headers:
        h.update(headers)
    body = None
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=h, method="POST" if body else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        content = r.read().decode("utf-8", errors="replace")
    return content if raw else json.loads(content)


def _last_user(messages):
    for m in reversed(messages or []):
        if m.get("role") == "user":
            return m.get("content", "")
    return ""


def _flatten(messages):
    """把系统提示+历史+问题拼成一段 plain prompt，供只接受单条 prompt 的网页接口使用。"""
    parts = []
    for m in messages or []:
        role = m.get("role")
        if role == "system":
            parts.append("[系统] " + m.get("content", ""))
        elif role == "user":
            parts.append(m.get("content", ""))
        elif role == "assistant":
            parts.append("[导师] " + m.get("content", "")[:500])
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# ChatGPT（chatgpt.com）网页内部接口
# ---------------------------------------------------------------------------
class ChatGPTSubscription:
    kind = "chatgpt"
    unit = "call"
    last_usage = None

    def __init__(self, access_token="", model="gpt-4o", api_base="https://chatgpt.com", timeout=120):
        self.access_token = (access_token or "").strip()
        self.model = model or "gpt-4o"
        self.api_base = (api_base or "https://chatgpt.com").rstrip("/")
        self.timeout = timeout

    def _headers(self):
        return {"Authorization": "Bearer " + self.access_token,
                "Origin": self.api_base, "Referer": self.api_base + "/",
                "Accept": "text/event-stream"}

    def chat(self, messages, **kwargs):
        if not self.access_token:
            return "[订阅连接失败] 未填写 ChatGPT access token"
        question = _last_user(messages)
        payload = {
            "action": "next",
            "model": self.model,
            "messages": [{
                "id": str(uuid.uuid4()), "author": {"role": "user"},
                "content": {"content_type": "text", "parts": [_flatten(messages)]},
            }],
            "parent_message_id": str(uuid.uuid4()),
            "conversation_id": None,
            "history_and_training_disabled": True,
        }
        try:
            raw = _request(self.api_base + "/backend-api/conversation", payload,
                           self._headers(), self.timeout, raw=True)
            # SSE：逐行 data: ...，最后一条含完整 message.content.parts
            best = ""
            for line in raw.splitlines():
                line = line.strip()
                if not line.startswith("data:"):
                    continue
                chunk = line[5:].strip()
                if chunk == "[DONE]":
                    continue
                try:
                    obj = json.loads(chunk)
                except json.JSONDecodeError:
                    continue
                msg = obj.get("message", {})
                if msg.get("author", {}).get("role") == "assistant":
                    parts = msg.get("content", {}).get("parts", [])
                    text = "\n".join(p for p in parts if isinstance(p, str))
                    if text:
                        best = text
            return best or "[订阅连接失败] 没解析到回复，接口可能已变更，请在高级里调整"
        except Exception as e:
            return "[订阅连接失败] %s" % _safe_error(e)

    def test(self):
        probe = [{"role": "user", "content": "只回复 OK 两个字母"}]
        reply = self.chat(probe)
        ok = not reply.startswith("[订阅连接失败]") and reply.strip() != ""
        return ok, ("连接成功，模型 %s 已响应：%s" % (self.model, reply[:40])) if ok else reply


# ---------------------------------------------------------------------------
# Claude（claude.ai）网页内部接口
# ---------------------------------------------------------------------------
class ClaudeSubscription:
    kind = "claude"
    unit = "call"
    last_usage = None

    def __init__(self, session_key="", model="claude-3-5-sonnet-20241022",
                 api_base="https://claude.ai", timeout=120):
        self.session_key = (session_key or "").strip()
        self.model = model or "claude-3-5-sonnet-20241022"
        self.api_base = (api_base or "https://claude.ai").rstrip("/")
        self.timeout = timeout

    def _headers(self):
        ck = self.session_key
        if not ck.lower().startswith("sessionkey="):
            ck = "sessionKey=" + ck
        return {"Cookie": ck, "Origin": self.api_base, "Referer": self.api_base + "/",
                "Accept": "text/event-stream, application/json"}

    def _org_id(self):
        data = _request(self.api_base + "/api/organizations", headers=self._headers(), timeout=self.timeout)
        if isinstance(data, list) and data:
            return data[0].get("id") or data[0].get("uuid")
        return None

    def chat(self, messages, **kwargs):
        if not self.session_key:
            return "[订阅连接失败] 未填写 Claude sessionKey"
        try:
            org = self._org_id()
            if not org:
                return "[订阅连接失败] 没能获取组织 ID，凭据可能已过期"
            conv = str(uuid.uuid4())
            payload = {
                "prompt": _flatten(messages),
                "timezone": "Asia/Shanghai",
                "model": self.model,
                "max_tokens_to_sample": 4096,
            }
            url = "%s/api/organizations/%s/chat_conversations/%s/completion" % (
                self.api_base, org, conv)
            raw = _request(url, payload, self._headers(), self.timeout, raw=True)
            parts = []
            for line in raw.splitlines():
                line = line.strip()
                if not line.startswith("data:"):
                    continue
                chunk = line[5:].strip()
                if not chunk or chunk == "[DONE]":
                    continue
                try:
                    obj = json.loads(chunk)
                except json.JSONDecodeError:
                    continue
                c = obj.get("completion")
                if isinstance(c, str):
                    parts.append(c)
            text = "".join(parts).strip()
            return text or "[订阅连接失败] 没解析到回复，接口可能已变更，请在高级里调整"
        except Exception as e:
            return "[订阅连接失败] %s" % _safe_error(e)

    def test(self):
        probe = [{"role": "user", "content": "只回复 OK 两个字母"}]
        reply = self.chat(probe)
        ok = not reply.startswith("[订阅连接失败]") and reply.strip() != ""
        return ok, ("连接成功，模型 %s 已响应：%s" % (self.model, reply[:40])) if ok else reply


# ---------------------------------------------------------------------------
# Gemini（gemini.google.com）网页内部接口
# ---------------------------------------------------------------------------
class GeminiSubscription:
    kind = "gemini"
    unit = "call"
    last_usage = None

    def __init__(self, cookies="", model="gemini-2.0-flash", api_base="https://gemini.google.com", timeout=120):
        self.cookies = (cookies or "").strip()
        self.model = model or "gemini-2.0-flash"
        self.api_base = (api_base or "https://gemini.google.com").rstrip("/")
        self.timeout = timeout

    def _headers(self):
        return {"Cookie": self.cookies, "Origin": self.api_base,
                "Referer": self.api_base + "/app"}

    def _at_token(self):
        """从 gemini.google.com/app 页面里抓 SNlM0e（即 at 参数）。"""
        req = urllib.request.Request(self.api_base + "/app", headers={"User-Agent": UA, "Cookie": self.cookies})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            html = r.read().decode("utf-8", errors="replace")
        m = re.search(r'"SNlM0e":"([^"]+)"', html)
        return m.group(1) if m else None

    def chat(self, messages, **kwargs):
        if not self.cookies:
            return "[订阅连接失败] 未填写 Gemini cookies"
        try:
            at = self._at_token()
            if not at:
                return "[订阅连接失败] 没能拿到 at token，凭据可能已过期或页面结构变了"
            question = _last_user(messages)
            # f.req 结构：第 3 项是问题数组；这里保留可占位的最小结构
            inner = json.dumps([question, None, None, None, None, None, None, None,
                                None, None, None, None, None, None, None, None, None,
                                None, None, None, None, None, None, None, None, None,
                                None, None, None, None, None, None, None, None, None,
                                None, None, None, None, None, None, None, None, None,
                                None, None, None, None, None, None, None, None, None,
                                None, None, None], ensure_ascii=False, separators=(",", ":"))
            freq = json.dumps([[["fll7Ad", inner, None, "generic"]]],
                              ensure_ascii=False, separators=(",", ":"))
            import urllib.parse
            body = urllib.parse.urlencode({"f.req": freq, "at": at}).encode("utf-8")
            req = urllib.request.Request(
                self.api_base + "/_/BardChatUi/data/assistant.lamda.BardFrontendService/StreamGenerate?rt=c",
                data=body, headers=dict(self._headers(), **{"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}),
                method="POST")
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read().decode("utf-8", errors="replace")
            # 响应形如 )]}'\n[[..."回答文本"...]]，取每行里看起来是回复的字符串
            for line in raw.splitlines():
                line = line.strip()
                if "[" not in line:
                    continue
                try:
                    arr = json.loads(line[line.find("["):])
                except (json.JSONDecodeError, ValueError):
                    continue
                found = _find_reply(arr)
                if found:
                    return found
            return "[订阅连接失败] 没解析到回复，接口可能已变更，请在高级里调整"
        except Exception as e:
            return "[订阅连接失败] %s" % _safe_error(e)

    def test(self):
        probe = [{"role": "user", "content": "只回复 OK 两个字母"}]
        reply = self.chat(probe)
        ok = not reply.startswith("[订阅连接失败]") and reply.strip() != ""
        return ok, ("连接成功，Gemini 已响应：%s" % reply[:40]) if ok else reply


def _find_reply(obj):
    """在 Gemini 嵌套数组里找导师回复文本：通常是第 2 项且为非空字符串。"""
    if isinstance(obj, list):
        # 顶层候选项
        for cand in obj:
            if isinstance(cand, list) and len(cand) >= 2 and isinstance(cand[1], str) and cand[1].strip():
                return cand[1]
        for sub in obj:
            r = _find_reply(sub)
            if r:
                return r
    return None


SUBSCRIPTION_PROVIDERS = {
    "chatgpt": ChatGPTSubscription,
    "claude": ClaudeSubscription,
    "gemini": GeminiSubscription,
}


def create_subscription(kind, cfg):
    kind = (kind or "").strip().lower()
    model = cfg.get("subscription_model", "")
    base = cfg.get("subscription_base", "")
    if kind == "chatgpt":
        return ChatGPTSubscription(access_token=cfg.get("chatgpt_token", ""),
                                    model=model or "gpt-4o", api_base=base or "https://chatgpt.com")
    if kind == "claude":
        return ClaudeSubscription(session_key=cfg.get("claude_session", ""),
                                  model=model or "claude-3-5-sonnet-20241022",
                                  api_base=base or "https://claude.ai")
    if kind == "gemini":
        return GeminiSubscription(cookies=cfg.get("gemini_cookies", ""),
                                  model=model or "gemini-2.0-flash",
                                  api_base=base or "https://gemini.google.com")
    return None
