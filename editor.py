"""Loopback-only import, processing and editing. The client never supplies a filesystem path."""
import errno
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def open_preview(url):
    try:
        if sys.platform == "darwin" and not os.environ.get("BROWSER"):
            return subprocess.run(["/usr/bin/open", url], timeout=8,
                                  stderr=subprocess.DEVNULL).returncode == 0
        return webbrowser.open(url)
    except (OSError, subprocess.TimeoutExpired, webbrowser.Error):
        return False


class Studio:
    """A single machine-local job. Swap projects only after successful processing."""

    def __init__(self, root, build, project=None):
        self.root = root
        self.build = build
        self.lock = threading.Lock()
        self.current = (secrets.token_hex(8), project)
        self.job = dict(stage="idle")

    def state(self):
        key, p = self.current
        if p is None:
            return dict(job=self.job)
        return dict(job=self.job, key=key, info=p.info, rate=p.rate, anchor=p.anchor, views=p.views,
                    quality=getattr(p, 'quality', 'off'))

    def progress(self, message, percent=None):
        self.job = dict(stage="running", message=message, percent=percent)

    def receive(self, stream, length, mode):
        if not re.fullmatch(r"(?:(?:fast|detail)-(?:full|close|both|edit|single)|full|close|both|edit)", mode):
            raise ValueError("请选择导出方式")
        if length < 12:
            raise ValueError("视频文件为空或不完整")
        if length > shutil.disk_usage(self.root).free - 128 * 1024**2:
            raise ValueError("本机可用空间不足，请清理后重试")
        if not self.lock.acquire(False):
            raise BlockingIOError("已有视频正在处理")
        key = secrets.token_hex(8)
        path = self.root / (key + ".mp4")
        try:
            self.progress("正在导入本机视频")
            with path.open("xb") as target:
                remaining = length
                while remaining:
                    block = stream.read(min(1024 * 1024, remaining))
                    if not block:
                        raise ValueError("导入中断，请重新选择视频")
                    if remaining == length and block[4:8] not in (b"ftyp", b"moov", b"mdat", b"wide", b"free"):
                        raise ValueError("请选择有效的 MP4、MOV 或 M4V 视频")
                    target.write(block)
                    remaining -= len(block)
            threading.Thread(target=self.process, args=(key, path, mode), daemon=False).start()
        except Exception:
            self.job = dict(stage="error", message="导入中断，请重新选择视频")
            self.lock.release()
            path.unlink(missing_ok=True)
            raise

    def export_ai(self, project, views):
        try:
            folder = project.save(views, self.progress)
            self.job = dict(stage="exported", count=len(views), folder=str(folder))
        except Exception as exc:
            self.job = dict(stage="error", message=f"增强失败 · {str(exc)[:240]}")
        finally:
            self.lock.release()

    def process(self, key, path, mode):
        result = dict(stage="error")
        try:
            self.progress("正在读取视频")
            project = self.build(path, mode, self.progress)
            editing = mode.endswith("edit")
            if editing:
                result = dict(stage="ready", message="分析完成，可以调整取景")
            else:
                folder = project.save(project.views, self.progress)
                result = dict(stage="done", count=len(project.views), folder=str(folder))
            previous_key, _ = self.current
            self.current = key, project if editing else None
            # A CLI-provided original is never inside the private session directory.
            (self.root / (previous_key + ".mp4")).unlink(missing_ok=True)
        except ValueError as exc:
            result["message"] = str(exc)
        except subprocess.CalledProcessError as exc:
            if exc.cmd[0] == "ffprobe":
                result["message"] = "视频无法读取，请检查文件是否完整"
            else:
                result["message"] = f"视频处理程序退出，错误码 {exc.returncode}"
        except PermissionError:
            result["message"] = "没有读写权限，请在系统设置中允许群舞直拍访问桌面文件夹"
        except OSError as exc:
            result["message"] = ("可用空间不足，请清理后重试" if exc.errno == errno.ENOSPC
                                 else f"文件读写失败 · {exc.strerror or exc}")
        except Exception as exc:
            result["message"] = f"{self.job.get('message', '处理')}时出错 · {type(exc).__name__}"
            print(f"处理失败：{exc}", file=sys.stderr)
        finally:
            try:
                if self.current[0] != key or self.current[1] is None:
                    path.unlink(missing_ok=True)
            finally:
                self.job = result
                self.lock.release()


def make_server(studio):
    prefix = "/" + secrets.token_hex(20) + "/"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, data, typ="application/json", code=200):
            blob = json.dumps(data, ensure_ascii=False).encode() if isinstance(data, dict) else data
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(blob)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(blob)

        def do_GET(self):
            if self.headers.get("Host") != address:
                return self.send_error(403)
            if self.path == prefix:
                return self.reply(Path(__file__).with_name("editor.html").read_bytes(),
                                  "text/html; charset=utf-8")
            if self.path == prefix + "state":
                return self.reply(studio.state())
            if self.path == prefix + "status":
                return self.reply(studio.job)
            key, project = studio.current
            if not project or self.path != prefix + "video/" + key:
                return self.send_error(404)
            try:
                stream = project.source.open("rb")
            except FileNotFoundError:
                return self.send_error(404)
            with stream:
                self.serve_video(stream)

        def serve_video(self, stream):
            size = os.fstat(stream.fileno()).st_size
            header = self.headers.get("Range")
            start, end = 0, size - 1
            if header:
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", header)
                if not match:
                    return self.send_error(416)
                start = int(match[1])
                end = min(end, int(match[2] or end))
                if start > end:
                    return self.send_error(416)
            self.send_response(206 if header else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Accept-Ranges", "bytes")
            remaining = end - start + 1
            self.send_header("Content-Length", str(remaining))
            if header:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            try:
                stream.seek(start)
                while remaining:
                    chunk = stream.read(min(remaining, 256 * 1024))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            if (self.headers.get("Host") != address or self.headers.get("Origin") != "http://" + address
                    or not self.path.startswith(prefix) or self.headers.get("Transfer-Encoding")):
                return self.send_error(403)
            route = self.path[len(prefix):]
            try:
                length = int(self.headers.get("Content-Length", 0))
                if route.startswith("import/") and self.headers.get_content_type() == "application/octet-stream":
                    self.connection.settimeout(60)
                    studio.receive(self.rfile, length, route[7:])
                    return self.reply(dict(accepted=True), code=202)
                if self.headers.get_content_type() != "application/json":
                    return self.send_error(403)
                if not 0 < length < 65536:
                    raise ValueError("参数长度无效")
                choices = json.loads(self.rfile.read(length))
                if not studio.lock.acquire(False):
                    raise BlockingIOError("已有视频正在处理")
                delegated = False
                try:
                    key, project = studio.current
                    if not project or route not in ("plan/" + key, "export/" + key):
                        return self.reply(dict(error="当前视频已更换，请刷新页面"), code=409)
                    supported = {(v["id"], v["mode"]) for v in project.views}
                    if not isinstance(choices, list) or len(choices) > len(supported) or any(
                            (c["id"], c["mode"]) not in supported for c in choices):
                        raise ValueError("请选择本片中的人物")
                    updated = project.prepare(choices)
                    if route.startswith("plan/"):
                        return self.reply(dict(views=updated))
                    if getattr(project, "quality", "off") != "off":
                        studio.progress("正在准备 AI 增强")
                        threading.Thread(target=studio.export_ai, args=(project, updated), daemon=False).start()
                        delegated = True
                        return self.reply(dict(accepted=True), code=202)
                    folder = project.save(updated)
                    return self.reply(dict(folder=str(folder)))
                finally:
                    if not delegated:
                        studio.lock.release()
            except BlockingIOError as exc:
                self.reply(dict(error=str(exc)), code=409)
            except (ValueError, KeyError, TypeError, IndexError, OSError, subprocess.CalledProcessError) as exc:
                self.reply(dict(error=str(exc)), code=400)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    address = f"127.0.0.1:{server.server_port}"
    return server, "http://" + address + prefix


def edit(project, build):
    with tempfile.TemporaryDirectory(prefix="dance-studio-") as folder:
        studio = Studio(Path(folder), build, project)
        server, url = make_server(studio)
        with server:
            if os.environ.get("DANCE_APP") == "1":
                # The app owns the other end of this pipe. No login item or daemon.
                print(url, flush=True)
                sys.stdout = sys.stderr

                def wait_for_quit():
                    sys.stdin.buffer.read()
                    server.shutdown()

                threading.Thread(target=wait_for_quit, daemon=True).start()
            else:
                print(f"本机页面 {url}\n按 Ctrl+C 结束。", flush=True)
                if not open_preview(url):
                    print("请复制上方完整地址，在浏览器中打开。", flush=True)
            try:
                server.serve_forever()
            finally:
                # Do not remove the private copy in the middle of an export.
                with studio.lock:
                    pass
