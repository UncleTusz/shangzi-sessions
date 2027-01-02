"""Create and verify a per-user Windows shortcut using the built-in Windows Script Host."""

import os
import shutil
import subprocess as sp
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "desktop"

# Pass all paths as data. The test harness can substitute an isolated desktop.
_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$desktop = $env:SZ_DESKTOP
if (!$desktop) { $desktop = [Environment]::GetFolderPath('DesktopDirectory') }
if (!$desktop -or !(Test-Path -LiteralPath $desktop -PathType Container)) {
    if ($env:SZ_ACTION -eq 'remove') { return }
    throw '无法定位当前用户的桌面'
}
$shell = New-Object -ComObject WScript.Shell
$names = @('会话库.lnk', '会话库 (Codex).lnk')
$entry = Join-Path $env:SZ_DIR 'open_sessions.pyw'
$icon = (Join-Path $env:SZ_DIR 'sessions.ico') + ',0'
$pythonArgs = '-B -I -X utf8 "' + $entry + '"'
$launcherArgs = '-3 ' + $pythonArgs
$free = $null
$existing = $null
foreach ($name in $names) {
    $path = Join-Path $desktop $name
    if (!(Test-Path -LiteralPath $path)) {
        if (!$free) { $free = $path }
        continue
    }
    $item = Get-Item -LiteralPath $path -Force
    if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { continue }
    try { $candidate = $shell.CreateShortcut($path) } catch { continue }
    if (($candidate.Arguments -notin @($pythonArgs,$launcherArgs)) -or
        ([IO.Path]::GetFileName($candidate.TargetPath) -notin @('pyw.exe','pythonw.exe'))) { continue }
    if ($env:SZ_ACTION -eq 'remove') {
        Remove-Item -LiteralPath $path
        Write-Output $path
    } else {
        $existing = $path
        break
    }
}
if ($env:SZ_ACTION -eq 'remove') { return }
$path = if ($existing) { $existing } else { $free }
if (!$path) { throw '两个快捷方式名称均已被占用，已保留原文件' }
$link = $shell.CreateShortcut($path)
$link.TargetPath = $env:SZ_PYTHON
$link.Arguments = if ([IO.Path]::GetFileName($env:SZ_PYTHON) -eq 'pyw.exe') { $launcherArgs } else { $pythonArgs }
$link.IconLocation = $icon
$link.WorkingDirectory = $env:SZ_DIR
$link.Description = '打开会话库 · Codex 和 ChatGPT 会话管理'
$link.Save()
$read = $shell.CreateShortcut($path)
if (!(Test-Path -LiteralPath $path -PathType Leaf) -or $read.TargetPath -ne $env:SZ_PYTHON -or
    $read.Arguments -ne $link.Arguments -or $read.WorkingDirectory -ne $env:SZ_DIR -or
    $read.IconLocation -ne $icon) { throw '无法验证桌面快捷方式' }
Write-Output $path
"""


def manage(base, *, remove=False, desktop=None):
    directory = Path(base) / "DesktopLauncher"
    env = dict(
        os.environ,
        SZ_DIR=str(directory),
        SZ_ACTION="remove" if remove else "install",
        SZ_DESKTOP=str(desktop) if desktop is not None else "",
    )
    if not remove:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        interpreter = shutil.which("pyw.exe") or (
            str(pythonw) if pythonw.is_file() else None
        )
        if not interpreter:
            raise RuntimeError("请安装带 pyw 或 pythonw 的 Windows Python。")
        env["SZ_PYTHON"] = interpreter
        directory.mkdir(parents=True, exist_ok=True)
        for name in ("open_sessions.pyw", "sessions.ico"):
            src, dst = ASSETS / name, directory / name
            if not dst.is_file() or dst.read_bytes() != src.read_bytes():
                shutil.copyfile(src, dst)

    result = sp.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
        env=env,
        capture_output=True,
        creationflags=sp.CREATE_NO_WINDOW,
        timeout=25,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip()[:400])
    return result.stdout.decode("utf-8-sig").strip()
