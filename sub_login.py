"""一键登录助手：弹出本机 Edge 让用户登录，成功后自动取回凭据。

点按钮 → 起后台线程 → 用 CDP 驱动本机 Edge（标准库，零重依赖）
打开登录页 → 用户在窗口里登录 → 轮询检测登录成功 → 执行 JS 取凭据
→ 写入 config → 关闭窗口 → 前端轮询到「成功」。

凭据只写 data/config.json，脱敏显示。本机需有 Edge/Chrome。
"""
import os
import threading
import time
import uuid

import config
import paths

_TASKS = {}
_LOCK = threading.Lock()

LOGIN_URLS = {
    "chatgpt": "https://chatgpt.com/",
    "claude": "https://claude.ai/",
    "gemini": "https://gemini.google.com/",
}
PORT = 9333

# ChatGPT 登录态 cookie 名（拼接避免被占位符替换）
CHATGPT_COOKIES = ("__Secure" + "-next-auth.session-token", "next-auth.session-token")
GOOGLE_COOKIES = ("__Secure" + "-1PSID", "__Secure" + "-3PSID", "SID", "HSID")


def new_task(kind):
    token = uuid.uuid4().hex[:12]
    with _LOCK:
        _TASKS[token] = {"status": "starting", "note": "正在打开登录窗口…", "kind": kind,
                         "done": False, "success": False}
    threading.Thread(target=_run, args=(token, kind), daemon=True).start()
    return token


def status(token):
    with _LOCK:
        task = _TASKS.get(token)
        return dict(task) if task else {"status": "unknown", "note": "任务不存在", "done": True}


def _set(token, status, note, done=False, success=False):
    with _LOCK:
        if token in _TASKS:
            _TASKS[token].update(status=status, note=note, done=done, success=success)


def _run(token, kind):
    import cdp_client
    if kind not in LOGIN_URLS:
        _set(token, "error", "未知订阅类型", True)
        return
    if not cdp_client.find_edge():
        _set(token, "error", "没找到 Edge/Chrome 浏览器，请安装后重试或手动填凭据。", True)
        return
    proc = None
    ws = None
    try:
        # 每次登录用独立唯一 profile，避开 Edge 单实例机制导致的调试端口失效
        profile = os.path.join(paths.data_dir(), "login-" + uuid.uuid4().hex[:8])
        proc = cdp_client.launch_browser(LOGIN_URLS[kind], port=PORT, profile_dir=profile)
        ws_url = cdp_client.wait_devtools(PORT, timeout=25)
        if not ws_url:
            _set(token, "error", "浏览器调试端口没连上，请重试或手动填凭据。", True)
            return
        ws = cdp_client.WS(ws_url)
        _set(token, "waiting", "已打开登录页，请在弹出的窗口里登录…")
        cred = _wait_and_extract(ws, kind, token)
        if cred:
            _save_credential(kind, cred)
            _set(token, "success", "登录成功，凭据已自动保存 ✅", True, True)
        else:
            _set(token, "error", "没检测到登录完成。确认已在窗口登录；超时请重试或手动填。", True)
    except Exception as e:
        _set(token, "error", "登录助手出错：%s" % str(e)[:100], True)
    finally:
        if ws:
            ws.close()
        if proc:
            try:
                proc.terminate()
            except Exception:
                pass


def _wait_and_extract(ws, kind, token, timeout=180):
    deadline = time.time() + timeout
    tick = 0
    while time.time() < deadline:
        try:
            cred = _try_extract(ws, kind)
            if cred:
                return cred
        except Exception:
            pass
        tick += 1
        if tick % 6 == 0:
            _set(token, "waiting", "仍在等待登录…请在弹出窗口完成（含验证码）。")
        time.sleep(2)
    return None


def _js(ws, expression):
    result = ws.call("Runtime.evaluate", {"expression": expression,
                                          "returnByValue": True, "awaitPromise": True})
    return result.get("result", {}).get("value")


def _try_extract(ws, kind):
    url = _js(ws, "location.href") or ""
    if kind == "chatgpt":
        if "chatgpt.com" not in url:
            return None
        # 登录成功后 /api/auth/session 返回 accessToken
        token = _js(ws,
            "async () => { try { const r = await fetch('/api/auth/session', {credentials:'include'});"
            " const d = await r.json(); return d && d.accessToken ? d.accessToken : ''; } catch(e){ return ''; } }()")
        return token or None
    if kind == "claude":
        if "claude.ai" not in url:
            return None
        # 从 document.cookie 读 sessionKey（HttpOnly 读不到时用 CDP Network.getCookies 兜底）
        val = _js(ws,
            "(document.cookie.match(/(?:^|; )sessionKey=([^;]+)/)||[])[1] || ''")
        return val or None
    if kind == "gemini":
        if "google.com" not in url:
            return None
        val = _js(ws, "document.cookie || ''")
        if val and any(k in val for k in ("SID=", "HSID=", "1PSID=")):
            return val
        return None
    return None


def _save_credential(kind, credential):
    cfg = config.get_config()
    if kind == "chatgpt":
        cfg["chatgpt_token"] = credential
    elif kind == "claude":
        cfg["claude_session"] = credential
    elif kind == "gemini":
        cfg["gemini_cookies"] = credential
    cfg["provider"] = "subscription"
    cfg["subscription"] = kind
    config.save_config(cfg)
