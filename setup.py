"""Install via the official CLI. Do not edit Codex configuration or user history."""

import json
import shutil
import subprocess as sp
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parent
source = root / "plugins/shangzi-sessions"
sys.path.insert(0, str(source))
from app import BASE, connect, request
from bridge import HIDE, executable

from desktop_shortcut import manage as manage_shortcut

name = "shangzi-sessions@shangzi-local"
dest = BASE / "marketplace"


def cli(*args):
    ret = sp.run(
        [executable(), "plugin", *args, "--json"],
        capture_output=True,
        creationflags=HIDE,
    )
    if ret.returncode:
        raise RuntimeError(ret.stderr.decode(errors="replace")[:800])
    return json.loads(ret.stdout)


def owned():
    market = next(
        (
            m
            for m in cli("marketplace", "list")["marketplaces"]
            if m["name"] == "shangzi-local"
        ),
        None,
    )
    if market and Path(market["root"]).resolve() != dest.resolve():
        raise RuntimeError("另有同名市场，保留原配置。请检查 shangzi-local 来源。")
    return bool(market)


def installed():
    return any(
        x["pluginId"] == name
        for x in cli("list", "--marketplace", "shangzi-local")["installed"]
    )


def stop():
    url = connect(False, False)
    if url:
        key = request(url, "ping")["key"]
        request(url, "stop")

        for _ in range(80):
            if not (BASE / "live.json").exists():
                return {"key": key, "url": url}
            time.sleep(0.15)
        raise RuntimeError("后台任务仍在退出，请稍后重试。")


def install_shortcut(desktop):
    try:
        path = manage_shortcut(BASE, desktop=desktop)
    except Exception as exc:
        raise RuntimeError(
            f"插件已安装，快捷方式未完成。{exc}\n"
            "可双击打开会话库.cmd，或运行 py -3 -B -X utf8 setup.py --shortcut-only 重试。"
        ) from exc
    print("桌面快捷方式已校验 · " + path)


def main(*, desktop=None):
    if sys.version_info < (3, 11):
        raise RuntimeError("请使用 Python 3.11 或更高版本。")
    import sqlite3

    sqlite3.connect(":memory:").execute(
        "create virtual table test using fts5(a,tokenize='trigram')"
    )
    ready = owned()
    if "--shortcut-only" in sys.argv:
        if "--remove" in sys.argv:
            raise ValueError("请分别执行快捷方式修复与卸载。")
        if (
            not ready
            or not installed()
            or not (dest / "plugins/shangzi-sessions/app.py").is_file()
        ):
            raise RuntimeError("尚未安装会话库，请先运行安装.cmd。")
        install_shortcut(desktop)
        return
    if "--remove" in sys.argv:
        if ready:
            stop()
            if installed():
                cli("remove", name)
            cli("marketplace", "remove", "shangzi-local")
        removed = manage_shortcut(BASE, remove=True, desktop=desktop)
        if removed:
            print("已清理会话库桌面快捷方式 · " + removed)
        print("插件已移除。原生会话与本机索引、设置和源文件均保留。")
        return
    previous = stop() if ready else None
    if root.resolve() != dest.resolve():
        for part in [".agents/plugins/marketplace.json", "plugins/shangzi-sessions"]:
            src = root / part
            to = dest / part
            if src.is_file():
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, to)
            else:
                shutil.copytree(
                    src,
                    to,
                    dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )
    if not ready:
        cli("marketplace", "add", str(dest))
    r = cli("add", name)
    cache = Path(r["installedPath"])
    if not installed():
        raise RuntimeError("未确认安装结果，请检查 Codex 插件列表。")
    for f in source.rglob("*"):
        if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
            if (cache / f.relative_to(source)).read_bytes() != f.read_bytes():
                raise RuntimeError("安装文件校验失败 " + f.name)
    if previous:
        # Reconnect open panels only when the same local account is still active.
        with (BASE / "startup.log").open("wb") as log:
            proc = sp.Popen(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    "import sys, json, app; app.serve(previous=json.load(sys.stdin.buffer))",
                ],
                cwd=cache,
                stdin=sp.PIPE,
                stdout=sp.DEVNULL,
                stderr=log,
                creationflags=HIDE | 0x200,
            )
            proc.stdin.write(json.dumps(previous).encode())
            proc.stdin.close()
            for _ in range(60):
                if (BASE / "live.json").exists() or proc.poll() is not None:
                    break
                time.sleep(0.2)
            if not connect(False, False):
                print("请通过「打开会话库」重新连接。")
    print("会话库已安装并校验 · " + r["version"])
    install_shortcut(desktop)
    print(
        "请在 Codex 设置的 Hooks 中审阅并信任本插件的 SessionStart 与 Stop，然后新建或恢复会话。"
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("操作未完成。", exc)
        sys.exit(1)
