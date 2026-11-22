"""访问口令：部署到公网时使用，本机/机房上课不配置即不启用。

- ACCESS_CODE：打开平台要先输入的口令（老师和学生共用）。
- TEACHER_CODE：进入教师端的口令；学生知道访问口令也进不了教师端。
两个口令都写在 backend/.env 里；为空表示不启用（与原来的本机上课方式完全一致）。
浏览器通过 Cookie 记住口令（30 天），换口令后旧 Cookie 自动失效。
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time

from . import config  # noqa: F401  先加载 backend/.env

ACCESS_CODE = os.getenv("ACCESS_CODE", "").strip()
TEACHER_CODE = os.getenv("TEACHER_CODE", "").strip()
A_COOKIE, T_COOKIE = "zk_access", "zk_teacher"
MAX_AGE = 30 * 24 * 3600

# 教师端接口：/api/teacher/ 下除这几个学生端也要读的 GET 以外全部需要教师口令
_T_OPEN_GET = {"/api/teacher/case", "/api/teacher/modules", "/api/teacher/mentor"}
# 不在 /api/teacher/ 下、但只有老师能做的写操作
_T_WRITE_PREFIX = ("/api/notices", "/api/resources", "/api/kb/")

_fails: dict[str, list[float]] = {}


def token(kind: str, code: str) -> str:
    return hashlib.sha256(f"zhike:{kind}:{code}".encode()).hexdigest()


def _ok(cookie: str | None, kind: str, code: str) -> bool:
    return not code or (bool(cookie) and hmac.compare_digest(cookie, token(kind, code)))


def access_ok(cookies: dict) -> bool:
    return _ok(cookies.get(A_COOKIE), "a", ACCESS_CODE)


def teacher_ok(cookies: dict) -> bool:
    return _ok(cookies.get(T_COOKIE), "t", TEACHER_CODE)


def needs_teacher(method: str, path: str) -> bool:
    if not TEACHER_CODE:
        return False
    if path.startswith("/api/teacher/"):
        return not (method == "GET" and path in _T_OPEN_GET)
    return method != "GET" and path.startswith(_T_WRITE_PREFIX)


def throttled(ip: str) -> bool:
    """同一 IP 10 分钟内输错 10 次就暂时锁住，防止暴力猜口令。"""
    now = time.time()
    hits = [t for t in _fails.get(ip, []) if now - t < 600]
    _fails[ip] = hits
    return len(hits) >= 10


def fail(ip: str) -> None:
    _fails.setdefault(ip, []).append(time.time())


def check(kind: str, code: str) -> bool:
    want = ACCESS_CODE if kind == "a" else TEACHER_CODE
    return bool(want) and hmac.compare_digest(code.strip().encode(), want.encode())


LOGIN_HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>知课 AI 实训平台</title>
<style>
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#F3F6FB;
font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;color:#0F2142}
.box{width:min(360px,calc(100vw - 32px));background:#fff;border:1px solid #E3E9F2;border-radius:16px;padding:28px 24px;
box-shadow:0 10px 30px rgba(15,33,66,.06)}
h1{font-size:20px;margin:0 0 6px}p{margin:0 0 18px;color:#5B6B85;font-size:14px}
input{width:100%;box-sizing:border-box;font-size:16px;padding:11px 12px;border:1px solid #CBD5E3;border-radius:10px;outline:none}
input:focus{border-color:#1A6DFF}
button{width:100%;margin-top:12px;font-size:16px;padding:11px;border:0;border-radius:10px;background:#1A6DFF;color:#fff;cursor:pointer}
.err{color:#DC2626;font-size:13.5px;min-height:20px;margin-top:8px}
</style></head><body><form class="box" id="f">
<h1>知课 AI 实训平台</h1><p>请输入老师提供的访问口令</p>
<input id="c" type="password" autocomplete="current-password" placeholder="访问口令" autofocus>
<button>进入平台</button><div class="err" id="e"></div></form>
<script>
document.getElementById("f").onsubmit=async ev=>{ev.preventDefault();
  const r=await fetch("/api/auth/login",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({kind:"a",code:document.getElementById("c").value})});
  if(r.ok)location.reload();else document.getElementById("e").textContent=(await r.json()).detail||"口令不正确";};
</script></body></html>"""
