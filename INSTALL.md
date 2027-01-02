# 在 Windows 上安装会话库

在最新版仓库根目录运行 `py -3 -B -X utf8 setup.py`，安装器会创建并校验当前用户的桌面快捷方式。若已安装同版插件，仅需补回图标，直接使用下方的 `--shortcut-only`。安装不会自动下载 ChatGPT 记录。在桌面对话中输入“使用 $shangzi-sessions 同步 ChatGPT 会话标题和项目”后再检查会话数量。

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

安装输出中还应出现“桌面快捷方式已校验”和实际路径。安装器使用 Windows 返回的桌面路径，支持重定向的桌面。启动器和图标位于 `%LOCALAPPDATA%\ShangziSessions\DesktopLauncher`。不必将安装包留在桌面。

如已安装同版，先用以下命令创建或修复桌面快捷方式。它只更新入口，保留运行中的服务和普通预览。未安装时请运行上面的完整安装命令。

```powershell
py -3 -B -X utf8 setup.py --shortcut-only
```

重复运行不会生成多个快捷方式。若“会话库”已被其他程序的快捷方式占用，会使用“会话库 (Codex)”。两者均被占用时保留已有文件并提示。桌面入口需要 Windows PowerShell、Windows Script Host 和 Python 的 `pyw.exe` 或 `pythonw.exe`。如果策略限制了快捷方式创建，保留已安装的插件，使用 **打开会话库.cmd** 启动。

执行完整升级前，请先处理待确认的预览，重装可能让普通预览失效。

从 1.0.0 或 1.1.0 更新到 1.2.1 时，在新版本目录重新运行安装脚本即可。无需先卸载。保留原有分类、自动命名开关、定时周期、锁定和索引。请从新版本重新打开面板，以加载新版界面。从 1.0.0 升级时会新增独立的整理模型设置，不要求重新整理旧会话。

### 3. 审核并打开面板

打开 **Codex → 设置 → Hooks**。由用户检查来自本插件的 `SessionStart` 和 `Stop` 命令，再决定是否信任。安装完成与钩子受信任是两种状态，不能仅凭插件列表就认定自动命名已运行。更新后可能需要重新审核。

双击桌面的绿色 **会话库** 图标，核对独立窗口能否正常显示。若 Codex 没有运行，启动器会尝试打开 Windows 应用包中的桌面端。如果没有找到应用，请手动打开 Codex 后再试。也可以在 Codex 对话中发送“使用 $shangzi-sessions 打开会话库”。在设置中查看“启用自动命名与定时检查”开关。首次运行需要建立本地索引。不要在安装过程中提交历史会话改名。

### 4. 验证成功

- 确认插件版本为 1.2.1，打开 **设置 → 智能整理模型**。新装或首次升级应显示 `gpt-6-luna`、Low、Standard。若用户已经选择其他配置，请保留。若首选项不可用，告知用户并等待选择，不要改用主对话模型。
- 看到「命名已暂停」时，先核对账号、网络或额度，再从「查看与继续」恢复。请勿自动重试或擅自提交批量预览。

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

卸载会清理指向本机会话库启动器的桌面快捷方式，保留其他同名快捷方式、原始会话、本机索引和设置。要移除正文索引，请先在设置里清除并确认。已经确认的改名和分组不会随卸载自动撤销。

[Codex 钩子说明](https://learn.chatgpt.com/docs/hooks#plugin-bundled-hooks) · [会话管理接口](https://learn.chatgpt.com/docs/app-server)
