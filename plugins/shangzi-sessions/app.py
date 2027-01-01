"""Entry point for local desktop UI, JSON commands and Codex lifecycle hooks."""

import json
import os
import re
import secrets
import subprocess as sp
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import chatgpt as cloud
from bridge import HIDE, Native
from engine import Engine, enc, now, stamp

HERE = Path(__file__).resolve().parent
BASE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ShangziSessions"
RUN = BASE / "live.json"
WEB = HERE / "ui"


def desktop():
    if os.name != "nt":
        return False
    cmd = r"""$a=Get-Process -Name ChatGPT,Codex -ErrorAction SilentlyContinue | Where-Object { $_.Path -match '\\OpenAI\.Codex_[^\\]+\\app\\(ChatGPT|Codex)\.exe$' -or $_.Path -match '\\Programs\\Codex\\Codex\.exe$' }; if ($a) { 'yes' }"""
    return (
        b"yes"
        in sp.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
            stdout=sp.PIPE,
            stderr=sp.DEVNULL,
            creationflags=HIDE,
            timeout=12,
        ).stdout
    )


def auth_stamp():
    p = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "auth.json"
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return None


def launch(url):
    for k, rel in [
        ("ProgramFiles(x86)", "Microsoft/Edge/Application/msedge.exe"),
        ("ProgramFiles", "Google/Chrome/Application/chrome.exe"),
    ]:
        path = Path(os.environ.get(k, "")) / rel
        if path.is_file():
            sp.Popen(
                [str(path), "--app=" + url, "--window-size=1260,846"],
                stdin=sp.DEVNULL,
                stdout=sp.DEVNULL,
                stderr=sp.DEVNULL,
            )
            return
    webbrowser.open(url)


class Controller:
    def __init__(self, native, path):
        self.e = Engine(native, path)
        self.jobs = {}
        self.work = threading.Lock()
        self.closing = False
        self.transfers = {}
        self.views = {}
        self.stamp = auth_stamp()
        self.lastcheck = 0
        self.identity = threading.RLock()
        self.checkpoint = now()
        self.queued = set()
        self.incoming = {}
        self.import_lock = threading.RLock()

    def verify(self):
        if self.e.n.demo:
            return
        with self.identity:
            if self.closing:
                raise ValueError("服务正在关闭，请重新打开")
            if self.stamp != auth_stamp():
                self.e.n.rpc.close()
                self.lastcheck = 0
                self.stamp = auth_stamp()
            if time.monotonic() - self.lastcheck > 8 or not self.lastcheck:
                try:
                    self.e.n.check()
                except Exception:
                    self.closing = True
                    raise
                self.lastcheck = time.monotonic()

    def start_job(self, fn):
        k = secrets.token_hex(10)
        self.jobs = {
            i: j
            for i, j in self.jobs.items()
            if now() - j["time"] < 7200 or not j["finished"]
        }
        j = self.jobs[k] = dict(
            finished=False, progress="等待执行", time=now(), cancelled=False
        )

        def run():
            try:
                with self.work:
                    self.verify()

                    def progress(s):
                        if self.closing or j["cancelled"]:
                            raise ValueError("操作已停止")
                        j.update(progress=s)

                    j["result"] = fn(progress)
            except Exception as ex:
                j["error"] = str(ex)[:260]
            finally:
                j["finished"] = True

        threading.Thread(target=run, daemon=True).start()
        return {"job": k}

    def tick(self):
        if not self.e.opts["active"] or self.work.locked() or self.e.paused:
            return

        def run(progress):
            old = self.checkpoint
            if self.e.paused:
                return
            self.e.sync(progress=progress)
            for i in list(self.e.rows):
                if self.closing or self.e.paused:
                    return
                t = self.e.rows.get(i)
                if not t or (
                    t["last"]
                    and t["updated"] < old - 2
                    and t["updated"] < self.e.load("lasttick", 0) - 2
                ):
                    continue
                try:
                    self.e.auto(i)
                except Exception as ex:
                    if self.e.paused:
                        return
                    self.e.last_error = str(ex)[:180]
            self.checkpoint = now()
            self.e.setting("lasttick", self.checkpoint)

        self.start_job(run)

    def event(self, p):
        i = p["id"]
        uuid.UUID(i)
        source = p.get("source")
        if i in self.queued and p["event"] == "Stop":
            return {}
        if p["event"] == "Stop":
            self.queued.add(i)

        def run(progress):
            try:
                if p["event"] == "Stop":
                    time.sleep(1)
                self.e.sync(only=i, progress=progress)
                with self.e.lock:
                    t = self.e.rows.get(i)
                    if not t:
                        return
                    if (
                        (
                            source == "startup"
                            or t["created"] >= self.e.load("installed", now()) - 2
                        )
                        and not t["managed"]
                        and not t["locked"]
                    ):
                        t["managed"] = True
                        self.e.save(t)
                if p["event"] == "Stop" and not self.e.paused:
                    self.e.auto(i)
            except Exception as ex:
                if not self.e.paused:
                    self.e.last_error = str(ex)[:180]
            finally:
                if p["event"] == "Stop":
                    self.queued.discard(i)

        return self.start_job(run)

    def dispatch(self, d):
        self.verify()
        m = d["method"]
        p = d.get("params", {})
        e = self.e
        if m == "ping":
            return {"ok": True, "demo": e.n.demo, "key": e.n.key}
        if m == "visible":
            self.views["window" if p.get("window") else "panel"] = dict(
                width=int(p["width"]), shown=now()
            )
            return {}
        if m == "views":
            return self.views
        if m == "stop":
            self.closing = True
            return {}
        if m == "window":
            url = self.url + "&standalone=1"
            if p:
                k = secrets.token_urlsafe(12)
                self.transfers[k] = p
                url += "&transfer=" + k
            launch(url)
            return {}
        if m == "transfer":
            return self.transfers.pop(p["key"], {})
        if m == "snapshot":
            return e.snapshot(p)
        if m == "chatgpt_sync":
            with self.import_lock:
                if not self.work.acquire(blocking=False):
                    raise ValueError("已有整理或同步任务，请完成后重试")
                try:
                    return cloud.import_snapshot(e, **p)
                finally:
                    self.work.release()
        if m == "chatgpt_upload":
            # Metadata can exceed Windows command-line limits. Publish only the complete batch.
            with self.import_lock:
                self.incoming = {
                    k: v for k, v in self.incoming.items() if now() - v["started"] < 600
                }
                key = p.get("batch")
                if not key:
                    if p.get("offset") != 0:
                        raise ValueError("缺少首批数据")
                    key = secrets.token_hex(12)
                    self.incoming[key] = dict(started=now(), owner=e.n.key, items=[])
                batch = self.incoming[key]
                if p["offset"] != len(batch["items"]):
                    raise ValueError("分批同步次序有误")
                if any(set(t) - cloud.FIELDS for t in p["items"]):
                    raise ValueError("禁止传入会话正文")
                batch["items"].extend(p["items"])
                if p.get("complete") is not True:
                    return dict(batch=key, received=len(batch["items"]))
                merged = dict(
                    items=batch["items"],
                    owner=batch["owner"],
                    complete=True,
                    total=p["total"],
                    groups=p["groups"],
                )
                self.incoming.pop(key)
                return self.dispatch(dict(method="chatgpt_sync", params=merged))
        if m == "chatgpt_drafts":
            return cloud.drafts(e)
        if m == "chatgpt_clear_drafts":
            return cloud.discard(e, p["ids"])
        if m == "find":
            result = e.snapshot(p)
            return dict(
                groups=result["groups"],
                count=len(result["rows"]),
                rows=[
                    dict(
                        id=t["id"],
                        source=t.get("source", "codex"),
                        branch=t.get("branch", False),
                        project=t.get("folder")
                        if cloud.is_cloud(t["id"])
                        else t.get("project"),
                        name=t["name"] or t["preview"],
                        section=t["section"],
                        original=t["original"],
                        locked=t["locked"],
                        archive=t["archive"],
                        updated=stamp(t["updated"]),
                    )
                    for t in result["rows"]
                ],
            )
        if m == "logs":
            return e.logs()
        if m == "preview":
            return e.preview(p["id"])
        if m == "rename":
            with e.lock:
                t = e.rows[p["id"]]
                if t["name"] != p["expected"] or p["updated"] != t["updated"]:
                    raise ValueError("会话已更改，请刷新后重试")
                ticket = e.propose("name", [p["id"]], p["name"])["ticket"]
                result = e.commit(ticket)
                if result["failed"]:
                    raise ValueError(result["failed"][0]["reason"])
                return result
        if m == "configure":
            return e.configure(p)
        if m == "models":
            return e.n.models()
        if m == "pause":
            return e.pause_info(True)
        if m in ("resume", "discard"):
            return self.start_job(
                lambda progress: e.resume(p["token"], progress, discard=m == "discard")
            )
        if m == "group":
            return e.group(**p)
        if m == "csv":
            return e.listing_csv(p["ids"])
        if m == "event":
            return self.event(p)
        if m == "cancel":
            j = self.jobs.get(p["id"])
            if j and j.get("cancellable"):
                j["cancelled"] = True
            return {}
        if m == "job":
            j = self.jobs.get(p["id"])
            if not j:
                raise ValueError("任务已过期，请刷新")
            return j.copy()
        if m == "pending":
            v = e.plans.get(p["ticket"])
            if not v:
                raise ValueError("预览已失效")
            return v
        if m == "sync":
            return self.start_job(
                lambda progress: e.sync(bool(p.get("rebuild")), progress=progress)
            )
        if m == "propose":
            if set(p) - {"op", "ids", "value"}:
                raise ValueError("无效的预览参数")
            result = self.start_job(lambda progress: e.propose(progress=progress, **p))
            self.jobs[result["job"]]["cancellable"] = True
            return result
        if m == "commit":
            return self.start_job(lambda progress: e.commit(progress=progress, **p))
        raise ValueError("未知命令")


def create_server(ctrl, previous=None):
    token = secrets.token_urlsafe(32)
    port = 0
    if previous and previous.get("key") == ctrl.e.n.key:
        match = re.fullmatch(
            r"http://127\.0\.0\.1:(\d+)/#([-_a-zA-Z0-9]{43})", previous["url"]
        )
        if match:
            port, token = int(match[1]), match[2]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, status, body, mime="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'; connect-src 'self'",
            )
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host") != ctrl.host or self.path not in [
                "/",
                "/app.js",
                "/style.css",
                "/mark.svg",
            ]:
                return self.reply(404, b"")
            name = self.path[1:] or "index.html"
            self.reply(
                200,
                (WEB / name).read_bytes(),
                {
                    "html": "text/html",
                    "js": "text/javascript",
                    "css": "text/css",
                    "svg": "image/svg+xml",
                }[name.split(".")[-1]],
            )

        def do_POST(self):
            if (
                self.path != "/api"
                or self.headers.get("Host") != ctrl.host
                or self.headers.get("Origin", "http://" + ctrl.host)
                != "http://" + ctrl.host
                or not secrets.compare_digest(
                    self.headers.get("Authorization", ""), "Bearer " + token
                )
            ):
                return self.reply(403, b"{}")
            try:
                n = int(self.headers["Content-Length"])
                if not 0 < n <= 8000000:
                    raise ValueError("请求过大")
                res = ctrl.dispatch(json.loads(self.rfile.read(n)))
                self.reply(200, enc(res).encode())
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                pass
            except Exception as ex:
                self.reply(400, enc({"error": str(ex)[:280]}).encode())

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    ctrl.host = "127.0.0.1:" + str(srv.server_port)
    ctrl.url = "http://" + ctrl.host + "/#" + token
    srv.timeout = 0.5
    return srv


def serve(demo=False, runfile=RUN, previous=None):
    import msvcrt

    runfile.parent.mkdir(parents=True, exist_ok=True)
    mutex = runfile.with_suffix(".lock").open("a+b")
    try:
        msvcrt.locking(mutex.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return
    if demo:
        from sample import Sample

        n = Sample()
    else:
        if not desktop():
            raise RuntimeError("请先打开 Codex 桌面端")
        n = Native()
    if demo:
        n.key += "-" + str(os.getpid())
    c = Controller(n, runfile.parent / n.key)
    if not c.e.load("installed", 0):
        c.e.setting("installed", now())
    srv = create_server(c, previous)
    tmp = runfile.with_suffix(".new")
    tmp.write_text(enc(dict(url=c.url, pid=os.getpid())), encoding="utf8")
    tmp.replace(runfile)

    def init(progress):
        c.e.sync(progress=progress)
        if demo:
            n.seed(c.e)

    j = c.start_job(init)
    try:
        check = time.monotonic()
        tick = check
        missing = 0
        while not c.closing:
            srv.handle_request()
            if not demo and time.monotonic() - check >= 10:
                check = time.monotonic()
                missing = 0 if desktop() else missing + 1
                if missing >= 2:
                    break
                c.verify()
                if check - tick >= c.e.opts["minutes"] * 60:
                    tick = check
                    c.tick()
            if j and c.jobs.get(j["job"], {}).get("finished"):
                c.e.last_error = c.jobs[j["job"]].get("error", c.e.last_error)
                j = None
    finally:
        c.closing = True
        srv.server_close()
        runfile.unlink(missing_ok=True)
        if c.work.acquire(timeout=2):
            c.e.close()
        mutex.close()


def request(url, method, p=None, timeout=65):
    addr, token = url.split("/#", 1)
    if not re.fullmatch(r"http://127\.0\.0\.1:\d+", addr):
        raise ValueError("服务地址错误")
    req = urllib.request.Request(
        addr + "/api",
        enc(dict(method=method, params=p or {})).encode(),
        {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            req, timeout=timeout
        ) as f:
            return json.load(f)
    except urllib.error.HTTPError as ex:
        raise ValueError(json.load(ex).get("error", "连接已失效"))


def connect(demo=False, create=True):
    base = BASE if not demo else BASE / "preview"
    f = base / "live.json"

    def find():
        try:
            u = json.loads(f.read_text("utf8"))["url"]
            if request(u, "ping", timeout=4)["demo"] == demo:
                return u
        except Exception:
            pass

    url = find()
    if url or not create:
        return url
    base.mkdir(parents=True, exist_ok=True)
    with (base / "startup.log").open("wb") as err:
        sp.Popen(
            [sys.executable, "-B", str(HERE / "app.py"), "serve"]
            + (["--demo"] if demo else []),
            cwd=HERE,
            creationflags=HIDE | 0x200 if os.name == "nt" else 0,
            stdin=sp.DEVNULL,
            stdout=sp.DEVNULL,
            stderr=err,
        )
    for _ in range(60):
        time.sleep(0.2)
        url = find()
        if url:
            return url
        if (base / "startup.log").stat().st_size > 0:
            break
    raise RuntimeError("启动失败，请检查 Codex 登录及 " + str(base / "startup.log"))


def main():
    args = sys.argv[1:]
    demo = "--demo" in args
    if demo:
        args.remove("--demo")
    action = args[0] if args else "window"
    if action == "serve":
        return serve(demo, BASE / "preview/live.json" if demo else RUN)
    if action == "hook":
        if os.getenv("SHANGZI_SESSION_CHILD"):
            return
        d = json.load(sys.stdin.buffer)
        i = d.get("session_id") or d.get("thread_id")
        if not i or d.get("agent_id") or d.get("stop_hook_active"):
            return
        if not desktop():
            return
        url = connect()
        request(
            url, "event", dict(id=i, source=d.get("source"), event=d["hook_event_name"])
        )
        return
    url = connect(demo, action != "stop")
    if not url:
        return
    if action == "panel":
        if len(args) > 1:
            if not re.fullmatch("[a-zA-Z0-9_-]+", args[1]):
                raise ValueError("预览编号无效")
            request(url, "pending", dict(ticket=args[1]))
            url += "&ticket=" + args[1]
        print(url)
        return
    if action == "call":
        d = json.load(sys.stdin.buffer)
        action = d["method"]
        p = d.get("params", {})
    else:
        p = {}
    if action == "find" and not p.get("q") and len(args) > 1:
        p = {"q": args[1]}
    if action in ("find", "snapshot"):
        for _ in range(120):
            if request(url, "snapshot", {"q": "__init__"})["synced"]:
                break
            time.sleep(0.25)
    res = request(url, action, p)
    if isinstance(res, dict) and "job" in res:
        while True:
            status = request(url, "job", {"id": res["job"]})
            if status["finished"]:
                if status.get("error"):
                    raise ValueError(status["error"])
                res = status.get("result")
                break
            time.sleep(0.4)
    print(enc(res))


if __name__ == "__main__":
    for s in [sys.stdout, sys.stderr]:
        if s:
            s.reconfigure(encoding="utf-8")
    try:
        main()
    except Exception as ex:
        if "hook" not in sys.argv:
            print(str(ex), file=sys.stderr)
            sys.exit(1)
