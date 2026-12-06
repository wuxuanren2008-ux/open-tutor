"""极简 CDP 客户端：用标准库跟 Chrome/Edge 的远程调试协议通信。

只实现一键登录所需的部分：启动带调试端口的浏览器、连页面、执行 JS、读 cookie。
不依赖 playwright/websocket 库，保持 exe 轻量；本机有 Edge 即可。
"""
import base64
import json
import os
import socket
import struct
import subprocess
import time
import urllib.request


def find_edge():
    for p in (
        os.environ.get("OPEN_TUTOR_EDGE", ""),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ):
        if p and os.path.isfile(p):
            return p
    return None


def launch_browser(url, port=9333, profile_dir=None):
    """启动带远程调试端口的独立浏览器窗口，打开 url。返回 Popen。"""
    exe = find_edge()
    if not exe:
        raise RuntimeError("没找到 Edge 或 Chrome 浏览器")
    args = [exe,
            "--remote-debugging-port=%d" % port,
            "--remote-allow-origins=*",
            "--no-first-run", "--no-default-browser-check",
            "--disable-features=TranslateUI,CalculateNativeWinOcclusion"]
    if profile_dir:
        profile_dir = os.path.abspath(profile_dir)
        os.makedirs(profile_dir, exist_ok=True)
        args.append("--user-data-dir=" + profile_dir)
    args.append(url)
    return subprocess.Popen(args)


def wait_devtools(port, timeout=20):
    """等调试端点就绪，返回首个 page 的 webSocketDebuggerUrl。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/json" % port, timeout=2) as r:
                targets = json.loads(r.read().decode("utf-8"))
            for t in targets:
                if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                    return t["webSocketDebuggerUrl"]
        except Exception:
            pass
        time.sleep(0.4)
    return None


class WS:
    """最小 WebSocket 客户端：文本帧、客户端掩码、同步收发。"""
    def __init__(self, ws_url, timeout=15):
        from urllib.parse import urlparse
        u = urlparse(ws_url)
        self.host = u.hostname
        self.port = u.port or 80
        self.path = u.path + ("?" + u.query if u.query else "")
        self.sock = socket.create_connection((self.host, self.port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET %s HTTP/1.1\r\nHost: %s:%d\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n"
               % (self.path, self.host, self.port, key))
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)

    def send(self, text):
        data = text.encode("utf-8")
        mask = os.urandom(4)
        n = len(data)
        header = bytearray([0x81])
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(header) + masked)

    def _recvn(self, n):
        out = b""
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise ConnectionError("closed")
            out += chunk
        return out

    def recv(self):
        b1, b2 = self._recvn(2)
        opcode = b1 & 0x0F
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack(">H", self._recvn(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", self._recvn(8))[0]
        if b2 & 0x80:
            mask = self._recvn(4)
            data = self._recvn(length)
            data = bytes(x ^ mask[i % 4] for i, x in enumerate(data))
        else:
            data = self._recvn(length)
        if opcode == 0x9:  # ping -> pong
            return self.recv()
        return data.decode("utf-8", errors="replace")

    def call(self, method, params=None, msg_id=1):
        payload = {"id": msg_id, "method": method}
        if params is not None:
            payload["params"] = params
        self.send(json.dumps(payload, ensure_ascii=False))
        while True:
            msg = json.loads(self.recv())
            if msg.get("id") == msg_id:
                return msg.get("result", {})

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass
