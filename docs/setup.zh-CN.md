# 安装、编译与部署

[← 返回 README](../README.zh-CN.md) | [English](setup.md) | **简体中文** | [日本語](setup.ja.md)

## 1. 环境要求

- **操作系统**：Windows 10 或 Windows 11 (x64)
- **游戏宿主**：已安装 `GakuLoader`（`version.dll`，ABI v1）的 `gakumas.exe`
- **Python**：Python 3.10+（仅需标准库；`numpy`、`Pillow` 和 `cv2` 为可选加速库）
- **编译工具链** *（仅从源码编译 `GakuAutoTools.dll` 时需要）*：Visual Studio 2022+（`v143` 或 `v145` MSVC x64 工具集）+ Windows 10/11 SDK

---

## 2. 编译与部署原生 DLL

```powershell
# 编译 Release x64 DLL + 执行契约一致性检查 + 运行 C++ 宿主测试
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Target All

# 将编译好的 GakuAutoTools.dll 部署到游戏目录的 GakuLoader\plugins 文件夹
# （会自动探测 GAKU_LOADER_PLUGINS / GAKU_GAME_ROOT / 常见路径，也可通过 -DeployDir 显式指定）
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Target Runtime -Deploy
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Target Runtime -Deploy -DeployDir "<path-to-game>\GakuLoader\plugins"
```

在缺少同级仓库（`GakuLoader`、`GakuMotion`、`ScreenshotManager`）的独立环境下运行 `-Target All` 或 `-Target Tests` 时，`tools/check_contract_headers.ps1` 会干净地跳过缺失的同级目录，同时校验 DLL 导出符号（`GakuPlugin_Query`、`GakuPlugin_QueryMetadata`）。

---

## 3. 原生插件配置

可选原生配置文件：`<game>\GakuLoader\Configs\gaku.autotools\config.json`

```json
{
  "port": 17170,
  "token": "",
  "enableVirtualInput": true,
  "enableUiProbe": true,
  "keepBottomOnStartup": false,
  "muteOnStartup": false
}
```

- HTTP 服务始终强制仅绑定本地回环地址（`127.0.0.1`）。
- 环境变量 `GAKU_AUTOTOOLS_PORT` 和 `GAKU_AUTOTOOLS_TOKEN` 会覆盖 `config.json` 中的对应设置。

---

## 4. Python 与 MCP 客户端环境变量

| 变量名 | 用途 |
|---|---|
| `GAKU_AUTOTOOLS_URL` | 覆盖完整基础 URL（默认 `http://127.0.0.1:17170`） |
| `GAKU_AUTOTOOLS_PORT` | 覆盖 DLL 与 Python 客户端共同使用的端口 |
| `GAKU_AUTOTOOLS_TOKEN` | 可选 `X-Gaku-Token` 鉴权请求头 |
| `GAKU_AUTOTOOLS_KEEP_BOTTOM` | `1`/`true` 时在启动时将 Unity 窗口、调试控制台和 F1 面板保持在 `HWND_BOTTOM` 且不抢占焦点 |
| `GAKU_AUTOTOOLS_MUTE` | `1`/`true` 时在启动时静音 `gakumas.exe` 及其子进程的 WASAPI 音频会话 |
| `GAKU_GAME_ROOT` | 显式指定包含 `gakumas.exe` / `GakuLoader` 的游戏根目录 |
| `GAKU_LOADER_ROOT` | 显式指定 `GakuLoader` 目录 |
| `GAKU_LOADER_PLUGINS` | 为 `-Deploy` 显式指定 `GakuLoader/plugins` 目录 |
| `GAKU_LOADER_INI` | 显式指定 `gakuloader.ini` 路径 |
| `GAKU_LOADER_LOG` | 显式指定 `gakuloader.log` 路径 |
| `GAKU_LAUNCHER_PATH` | 显式指定游戏启动器快捷方式（`.lnk`）或 `gakumas.exe` 路径 |
| `GAKU_AUTOTOOLS_CAPTURES` | 覆盖默认截图输出目录（`./captures`） |
| `GAKU_FLOWS_DIR` | 额外扫描 `*.flow.json` 文件的目录 |
| `GAKU_AGENTS_DIR` | 用于扫描 Flow 与 Skill 的工作区 `.agents` 目录 |
| `GAKU_AUTOTOOLS_PYTHON` | 为独立 Skill 包装脚本覆盖 `GakuAutoTools/python` 路径 |

### MCP 客户端配置示例

完整模板见 [mcp_config.example.json](../mcp_config.example.json)。在 Antigravity（`~/.gemini/config/mcp_config.json`）或 Cursor（`~/.cursor/mcp.json`）中可按如下方式配置：

```json
{
  "mcpServers": {
    "gaku-autotools": {
      "command": "python",
      "args": ["<path-to-GakuAutoTools>/python/gaku_mcp_server.py"],
      "env": {
        "GAKU_AUTOTOOLS_PORT": "17170",
        "GAKU_GAME_ROOT": "<optional-path-to-gakumas>"
      }
    }
  }
}
```

### 安装内置 Agent Skills（Antigravity）

将 [`skills/`](../skills/)（`gakumas-title-to-home` 与 `gakumas-dance-room-repro`）复制到你工作区的 `.agents/skills/` 目录下，Antigravity 即可自动发现它们。

### 可选冷启动启动器（Mod-Directory）

若希望智能体能够从游戏未启动状态（`game_not_running`）自动完成启动、登录/弹窗清理直至任务结束：

1. 从 [Gaku-Mod-Tools/Mod-Directory](https://github.com/Gaku-Mod-Tools/Mod-Directory) 自选并安装任意第三方免 DMM 启动器（例如 [`Gakumas_Launcher`](https://github.com/a4nqi3n/Gakumas_Launcher) 或 [`gakumas-launcher`](https://github.com/i0rph/gakumas-launcher)）。GakuAutoTools 不内置、也不管理启动器二进制文件或账号凭证。
2. 在 MCP 的 `env` 中配置 `GAKU_LAUNCHER_PATH`（或在 `GAKU_GAME_ROOT` 下放置 `gakumas (bypass DMM).lnk` 快捷方式，或直接向 `gaku_launch_game` 传入 `target_path`）。
3. 调用 `gaku_launch_game` 时，GakuAutoTools 可按需切换 `gakuloader.ini` 配置档案（`debug` / `hiro`），在启动前清理损坏的 Unity `Screenmanager` 横屏注册表分辨率残留，以分离进程拉起游戏并持续轮询 `/health` 直至在线——随后即可直接串联 `gaku_flow_run(flow="title_to_home")` 与下游工作流，并在任务结束后调用 `gaku_stop_game` 退出。

---

## 5. `hiro-gakumas-hero` 集成

```powershell
$env:HIRO_DEVICE = "gaku"
$env:HIRO_RUNTIME = "own"
# 运行 hiro 时保留日文原版 UI 文本：
python python\probe_m0.py profile hiro
```

如需在本地调试时重新启用 `GakuLocalify.dll`：

```powershell
python python\probe_m0.py profile debug
```

---

## 6. 验证与故障排除

```powershell
# 离线与在线环境检查（不会点击任何 UI）
python python\doctor.py
python python\doctor.py --json

# 运行完整的零依赖 Python 测试套件
python -m unittest discover -s python -p "test_*.py" -v
```

常见问题：
- **`game_not_running` / `127.0.0.1:17170` 连接被拒绝**：确认存在 `version.dll`（`GakuLoader`）、`GakuAutoTools.dll`，且 `gakuloader.ini` 的 `[plugins]` 段中设置了 `GakuAutoTools.dll = true`。
- **`/ui/snapshot` 或 `/call` 返回 HTTP `503`**：场景加载期间 Unity 主线程繁忙。`ui_snapshot` 和 `wait_for` 会自动重试；超时的原生主线程任务会通过 `MainThreadTaskPhase` 被原子取消。
- **崩溃后 Unity 窗口方向或尺寸异常**：`GakuAutoToolsClient.launch_game` 会在启动前自动清理异常的 Unity `Screenmanager Resolution Width/Height`（`width > height`）注册表键。
