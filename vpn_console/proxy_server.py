"""
雷火内网 HTTP 正向代理
手机配这个代理后，流量经本机走雷火内网
启动: python vpn_console/proxy_server.py   (默认 127.0.0.1:7863)
"""
import socket
import select
import threading
import sys
import os
from http.server import HTTPServer, BaseHTTPRequestHandler


class ProxyHandler(BaseHTTPRequestHandler):
    """HTTP 正向代理，支持 CONNECT 隧道"""

    def do_CONNECT(self):
        """HTTPS 隧道"""
        host, port_str = self.path.rsplit(':', 1)
        port = int(port_str)
        try:
            remote = socket.create_connection((host, port), timeout=30)
            self.send_response(200, 'Connection Established')
            self.end_headers()
            # 刷新确保 200 已发送
            self.wfile.flush()
            self._tunnel(self.connection, remote)
        except Exception as e:
            self.send_error(502, f"Connection failed: {e}")

    def do_GET(self):
        self._forward_request()

    def do_POST(self):
        self._forward_request()

    def do_PUT(self):
        self._forward_request()

    def do_DELETE(self):
        self._forward_request()

    def do_HEAD(self):
        self._forward_request()

    def do_OPTIONS(self):
        self._forward_request()

    def _forward_request(self):
        """HTTP 请求转发"""
        try:
            url = self.path
            if not url.startswith('http://'):
                self.send_error(400, "Only absolute URLs supported")
                return

            from urllib.parse import urlparse
            parsed = urlparse(url)
            host = parsed.hostname
            port = parsed.port or 80
            path = parsed.path or '/'
            if parsed.query:
                path += '?' + parsed.query

            remote = socket.create_connection((host, port), timeout=30)

            # 请求行
            req_line = f"{self.command} {path} HTTP/1.0\r\n"
            remote.sendall(req_line.encode())

            # 头部（去掉 Proxy- 开头的）
            for header, value in self.headers.items():
                if header.lower().startswith('proxy-'):
                    continue
                remote.sendall(f"{header}: {value}\r\n".encode())
            remote.sendall(b"\r\n")

            # Body
            content_length = int(self.headers.get('Content-Length', 0))
            if content_length > 0:
                body = self.rfile.read(content_length)
                remote.sendall(body)

            # 读响应
            resp = b""
            while True:
                chunk = remote.recv(65536)
                if not chunk:
                    break
                resp += chunk
            remote.close()

            self.wfile.write(resp)
        except Exception as e:
            try:
                self.send_error(502, f"Forward failed: {e}")
            except:
                pass

    def _tunnel(self, client: socket.socket, remote: socket.socket):
        """双向原始 TCP 转发"""
        sockets = [client, remote]
        try:
            # 先清掉客户端缓冲区里可能残留的数据
            client.setblocking(False)
            remote.setblocking(False)
            while True:
                rlist, _, xlist = select.select(sockets, [], sockets, 60)
                if xlist:
                    break
                if not rlist:
                    break
                for sock in rlist:
                    other = remote if sock is client else client
                    try:
                        data = sock.recv(65536)
                        if not data:
                            return
                        other.sendall(data)
                    except (BlockingIOError, InterruptedError):
                        continue
                    except Exception:
                        return
        except Exception:
            pass
        finally:
            for s in sockets:
                try:
                    s.close()
                except Exception:
                    pass

    def log_message(self, fmt, *args):
        print(f"[{self.client_address[0]}] {fmt % args}")


class ThreadedProxyServer(HTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def process_request(self, request, client_address):
        t = threading.Thread(
            target=self.process_request_thread,
            args=(request, client_address),
            daemon=True,
        )
        t.start()


if __name__ == "__main__":
    port = int(os.environ.get("PROXY_PORT", 7863))
    listen = os.environ.get("PROXY_LISTEN", "127.0.0.1")
    server = ThreadedProxyServer((listen, port), ProxyHandler)
    print(f"[雷火内网代理] 启动于 http://{listen}:{port}")
    print(f"[雷火内网代理] 手机配置 HTTP 代理: proxy.dengqile.online:443")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[雷火内网代理] 已停止")
        server.shutdown()
