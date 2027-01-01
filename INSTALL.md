# 在 Windows 上安装会话库

## 交给 Codex 自动安装

将 [README 首页的一句话](README.md#一句话让-codex-安装)发给 Codex 即可。下面是安装时可逐步核对的流程。安装会在当前用户下注册一个本地插件市场。保留原 Codex 图标、原始会话和其他插件。

### 1. 下载完整仓库并检查环境

从[项目主页](https://github.com/UncleTusz/shangzi-sessions)选择 **Code → Download ZIP**，完整解压到新目录。也可用 Git 克隆到未占用的目录。必须保留 `.agents/plugins/marketplace.json` 和 `plugins/shangzi-sessions/.codex-plugin/plugin.json` 两个清单。不要只下载某个 Python 文件。

在解压后的仓库根目录打开 PowerShell，检查脚本和本机环境。

```powershell
py -3 -V
codex --version
codex login status
codex plugin --help
```

需要 Python 3.11 或更高版本、支持插件的 Codex CLI，以及已登录的 ChatGPT 账号。请核对 CLI 与桌面端使用相同账号。若尚未登录，由本人完成登录。插件运行时不需要额外的 pip 依赖。Edge 或 Chrome 可以承载独立窗口。

### 2. 安装并核对

双击 **安装.cmd**，或在仓库根目录运行以下命令。

```powershell
py -3 -B -X utf8 setup.py
codex plugin list --marketplace shangzi-local --json
```

确认输出包含 `shangzi-sessions@shangzi-local` 且 `enabled` 为 `true`。安装脚本调用官方 CLI，把插件文件复制到当前用户的本地市场，再校验安装缓存。若发现同名市场来自其他位置，会停止并提示。

如已安装同一版且运行正常，直接检查状态即可。更新前先处理待确认的预览，重装可能让未提交的预览失效。

### 3. 审核并打开面板

打开 **Codex → 设置 → Hooks**。由用户检查来自本插件的 `SessionStart` 和 `Stop` 命令，再决定是否信任。安装完成与钩子受信任是两种状态，不能仅凭插件列表就认定自动命名已运行。更新后可能需要重新审核。

新建或恢复会话后，向 Codex 发送“使用 $shangzi-sessions 打开会话库”。也可双击 **打开会话库.cmd**。在设置中查看“启用自动命名与定时检查”开关。首次运行需要建立本地索引。不要在安装过程中提交历史会话改名。

### 4. 验证成功

- 能看到已有会话并搜索正文，说明面板与本地读取服务已连通。
- 要测试自动命名，可在**新会话**中发送“为虚构项目青岚体育场写一句屋顶设计说明”。回复结束后等待标题更新。继续发送“好的，继续”，观察标题保持稳定。
- 在测试会话中手动改名，再切换任务，确认手动标题保留。若用户未要求创建测试会话，可以报告已完成的环境检查，将实际改名标注为待验证。

## 故障排查

| 现象 | 处理方式 |
| --- | --- |
| 找不到 py | 安装带 Python Launcher 的 Python 3.11 或更高版本，再打开终端 |
| 找不到 codex 或没有 plugin 命令 | 检查 Windows 桌面应用与 CLI 安装版本 |
| 只有面板能打开，标题不更新 | 检查两个 Hook 的信任状态、自动命名开关、锁定状态、当前账号与额度 |
| 面板提示连接失效 | 从 Codex 重新打开面板。不要保存或分享带本机访问令牌的网址 |
| 已归档会话不能改名 | 先恢复会话，再请求生成标题 |
| 旧会话尚未命名 | 点击“生成并预览”，核对后再提交 |

## 停止与卸载

临时暂停智能命名可使用面板设置。双击 **停止后台服务.cmd** 可结束本次服务，下一次受信任的会话事件可以再次启动它。

卸载时双击 **卸载.cmd**，也可以在仓库根目录执行以下命令。

```powershell
py -3 -B -X utf8 setup.py --remove
```

卸载保留原始会话、本机索引和设置。要移除正文索引，请先在设置里清除并确认。已经确认的改名和分组不会随卸载自动撤销。

[Codex 钩子说明](https://learn.chatgpt.com/docs/hooks#plugin-bundled-hooks) · [会话管理接口](https://learn.chatgpt.com/docs/app-server)
