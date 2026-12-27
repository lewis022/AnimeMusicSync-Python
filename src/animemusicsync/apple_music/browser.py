"""One-use loopback callback for user-initiated MusicKit authorization."""

import re
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from .session import Stop

PAGE = """<!doctype html><meta charset=utf-8><meta name=referrer content=no-referrer>
<title>AnimeMusicSync</title><h2>Apple Music 授权</h2>
<button disabled>使用 Apple Music 登录</button><p>正在加载 MusicKit…</p>
<script>
const button=document.querySelector('button'), info=document.querySelector('p');
document.addEventListener('musickitloaded',async()=>{
 try {
 await MusicKit.configure({developerToken:'DEVELOPER',app:{name:'AnimeMusicSync',build:'0.1'}});
 button.disabled=false; info.textContent='请核对 Apple 账号后继续。';
 button.onclick=async()=>{
  button.disabled=true;
  try {
   const token=await MusicKit.getInstance().authorize();
   if(!token) throw Error();
   const r=await fetch(location.pathname,{method:'POST',headers:{'Content-Type':'text/plain'},body:token});
   info.textContent=r.ok?'请回到程序查看地区核验结果。':'回调已失效，请重试。';
  }catch{info.textContent='未完成登录，请关闭页面并返回程序。';}
 };
 }catch{info.textContent='MusicKit 配置不可用。';}
});
</script><script src="https://js-cdn.music.apple.com/musickit/v3/musickit.js"></script>"""


def authorize(developer: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+", developer):
        raise Stop("项目授权配置格式错误")
    path = "/" + secrets.token_urlsafe(32)
    tokens: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, format: str, *args: Any) -> None:
            pass

        def do_GET(self) -> None:
            if self.path != path or self.headers.get("Host") != host:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(PAGE.replace("DEVELOPER", developer).encode())

        def do_POST(self) -> None:
            size = self.headers.get("Content-Length", "")
            if (
                self.headers.get("Origin") != origin
                or self.headers.get("Host") != host
                or self.path != path
                or not re.fullmatch("[0-9]{1,5}", size)
                or not 0 < int(size) <= 16384
            ):
                self.send_error(403)
                return
            value = self.rfile.read(int(size))
            if len(value) != int(size) or not re.fullmatch(rb"[!-~]+", value):
                self.send_error(400)
                return
            tokens.append(value.decode("ascii"))
            self.send_response(204)
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        origin = "http://" + host
        server.timeout = 0.5
        if not webbrowser.open(origin + path):
            raise Stop("无法打开默认浏览器")
        end = time.monotonic() + 180
        while not tokens and time.monotonic() < end:
            server.handle_request()
    if not tokens:
        raise Stop("登录已超时，未替换本地授权")
    return tokens[0]
