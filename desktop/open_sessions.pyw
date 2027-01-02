"""Windowed launcher, installed outside the versioned plugin cache."""

import ctypes
import os
import subprocess as sp
import sys
import time
from pathlib import Path


def start_desktop():
    # The MSIX application is called ChatGPT in some desktop releases.
    result = sp.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "Get-StartApps | Where-Object { $_.AppID -like 'OpenAI.Codex_*!App' } | Select-Object -First 1 -ExpandProperty AppID",
        ],
        creationflags=sp.CREATE_NO_WINDOW,
        capture_output=True,
        timeout=15,
    )
    app_id = result.stdout.decode("ascii", "ignore").strip()
    if not (app_id.startswith("OpenAI.Codex_") and app_id.endswith("!App")):
        raise RuntimeError("未找到桌面应用，请先打开 Codex，再双击会话库。")
    os.startfile("shell:AppsFolder\\" + app_id)


def main():
    plugin = (
        Path(__file__).resolve().parents[1]
        / "marketplace"
        / "plugins"
        / "shangzi-sessions"
    )
    if not (plugin / "app.py").is_file():
        raise RuntimeError("未找到会话库，请重新运行安装.cmd。")
    sys.path.insert(0, str(plugin))
    import app

    if not app.desktop():
        start_desktop()
        for _ in range(25):
            time.sleep(1)
            if app.desktop():
                time.sleep(2)
                break
        else:
            raise RuntimeError("Codex 尚未就绪，请打开 Codex 后再试。")

    # Use the installed entry point to connect to the current instance, not a saved URL.
    result = sp.run(
        [
            str(Path(sys.executable).with_name("python.exe")),
            "-B",
            "-X",
            "utf8",
            str(plugin / "app.py"),
            "window",
        ],
        cwd=plugin,
        creationflags=sp.CREATE_NO_WINDOW,
        capture_output=True,
        timeout=80,
    )
    if result.returncode:
        raise RuntimeError("会话库启动失败，请检查 Codex 登录状态后重试。")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None, str(exc), "会话库", 0x10)
