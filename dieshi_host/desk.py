"""Run a synthetic, loopback-only demo. No real account or MCP client."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import webbrowser
from dieshi_core.ledger import Invalid

HERE=Path(__file__).resolve().parent
TYPES={"/":("desk.html","text/html; charset=utf-8"),"/desk.js":("desk.js","text/javascript; charset=utf-8"),
       "/desk.css":("desk.css","text/css; charset=utf-8"),"/paper.svg":("paper.svg","image/svg+xml")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send_body(self,code,content,kind="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Security-Policy",
          "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def json(self,status,body):
        self.send_body(status,json.dumps(body,ensure_ascii=False).encode())

    def ok(self):
        return self.headers.get_all("Host")==[self.server.host]

    def do_GET(self):
        if not self.ok() or self.path not in self.server.assets:
            return self.send_body(404,b"")
        f,kind=self.server.assets[self.path]
        self.send_body(200,(HERE/f).read_bytes(),kind)

    def do_POST(self):
        if (not self.ok() or self.path!="/api" or
                self.headers.get_all("Origin")!=["http://"+self.server.host] or
                self.headers.get_all("Content-Type")!=["application/json"] or
                self.headers.get("Transfer-Encoding") or
                not secrets.compare_digest(self.headers.get("X-Desk","").encode(),self.server.token.encode())):
            return self.json(403,dict(error="本次连接没有通过验证，请使用本次启动时打开的页面。"))
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 1<=n<=8192:
                return self.json(400,dict(error="请缩短输入。"))
            inp=json.loads(self.rfile.read(n))
            if inp=={"op":"quit"}:
                self.json(200,dict(closed=True))
                threading.Thread(target=self.server.shutdown,daemon=True).start()
                return
            self.json(200,self.server.desk.act(inp))
        except Invalid as exc:
            self.json(409,dict(error=str(exc)))
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
            self.json(400,dict(error="请核对输入后重试。"))
        except (ConnectionError,TimeoutError):
            return
        except Exception:
            self.json(503,dict(error="暂时读不到原来的资料。请检查目录权限和连接，再刷新页面。"))


class LocalServer(ThreadingHTTPServer):
    def __init__(self,desk,assets):
        self.desk=desk
        self.assets=assets
        self.token=secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1",0),Handler)
        self.host="127.0.0.1:"+str(self.server_port)
        self.url="http://"+self.host+"/#"+self.token

    def get_request(self):
        sock,addr=super().get_request()
        sock.settimeout(8)
        return sock,addr

    def handle_error(self,request,client_address):
        pass


class DemoServer(LocalServer):
    def __init__(self,path):
        from .demo import Desk
        super().__init__(Desk(path),TYPES)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home",type=Path,required=True,help="独立示例目录，不得使用日常库")
    parser.add_argument("--no-browser",action="store_true")
    args=parser.parse_args()
    os.umask(0o077)
    try:
        with DemoServer(args.home) as srv:
            print("叠时 · 纸上试用室    只用虚构资料，不接模型和真实心潮。",flush=True)
            print(srv.url,flush=True)
            if not args.no_browser:
                webbrowser.open(srv.url)
            try:
                srv.serve_forever(poll_interval=0.15)
            except KeyboardInterrupt:
                pass
            finally:
                srv.desk.window.close()
    except Exception:
        print("没有打开指定的示例库。请确认示例目录归你所有、只有你能读写，且本机回环连接可用。",file=sys.stderr)
        return 2
    return 0
