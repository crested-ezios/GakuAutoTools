<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/GakuAutoTools-logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/GakuAutoTools-logo-light.svg">
    <img src="assets/GakuAutoTools-logo-light.svg" width="460" alt="GakuAutoTools — MCP automation for Gakumas">
  </picture>
</p>

<p align="center"><b>AI 智能体在后台操作《学园偶像大师》，你的鼠标与前台始终归你。</b></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-513BDF" alt="MIT 许可证"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-513BDF" alt="Windows 10 和 11">
  <img src="https://img.shields.io/badge/MCP-server-513BDF" alt="MCP 服务器">
  <img src="https://img.shields.io/badge/Python-3.10%2B%20stdlib-513BDF" alt="Python 3.10+ 纯标准库">
</p>

<p align="center"><a href="README.md">English</a> | <b>简体中文</b> | <a href="README.ja.md">日本語</a></p>

GakuAutoTools 让 Antigravity、Claude、Codex、Cursor 或任何 MCP 客户端在后台读取并操作运行中的《学园偶像大师》（`gakumas.exe`）。它可以按文本或节点点击、滑动、等待场景/动作就绪、编排声明式流程并采集可复现证据包——全程不劫持你的物理鼠标、不强制置顶游戏窗口，也不和 `GakuLocalify` 抢文本 Hook。

## 为什么用 GakuAutoTools

- **不抢鼠标也不抢前台窗口**：`VirtualInput` 通过 `gakuloader.hooks` 将 `GetCursorPos` / `GetKeyState` / `GetAsyncKeyState` 隔离伪装在 Unity 窗口线程上，后台直接投递输入。
- **从游戏未启动到任务完成的完整闭环**：配合 [Gaku-Mod-Tools/Mod-Directory](https://github.com/Gaku-Mod-Tools/Mod-Directory) 收录的可选第三方启动器，AI 可独立完成冷启动拉起、标题/更新/活动弹窗清理、业务流程执行、证据导出与温和退游；支持参数化 `keep_bottom`（主窗口、调试控制台与 F1 面板保持桌面最底层不抢焦点）、`mute`（进程级 WASAPI 静音）及任务栏稳定性自愈，完全不打扰前台全屏应用或 IDE。
- **读真实 Unity UI 树，省 Token 且免 Hook 冲突**：`Il2CppUiProbe` 在主线程按需遍历激活的 `Canvas`，输出去重紧凑文本、节点路径与矩形坐标，避免全屏盲猜。
- **后台抓帧零 Base64 膨胀**：`/frame.raw` 输出原生二进制 BGR24 帧（已加载 `ScreenshotManager` 时复用其 Provider，未加载时懒挂载 D3D12 `Present`）；MCP 截图只返回落盘路径或纯数值差值。
- **内置 F1 监控看板**：插件接入 `GakuLoader` F1 面板（Dear ImGui），内置绘制矢量 Icon 与版本号，实时展示 HTTP Server 监听状态、各子系统就绪度、Agent 活动状态与最近请求记录，并支持一键开关 `Input Guard`。
- **插件解耦与真·零依赖 Python**：`GakuAutoTools.dll` 自身零业务头文件依赖，Python 端（`client.py`、`gaku_mcp_server.py`、`doctor.py`、`repro_bundle.py`、`flow_runner.py` 等）纯 Python 3.10+ 标准库即可运行。

## 快速开始

将 `GakuAutoTools.dll` 部署到 `<游戏目录>/GakuLoader/plugins/`（或用 `build.ps1` 从源码编译），再把 MCP 服务写入客户端配置（模板见 [mcp_config.example.json](mcp_config.example.json)）：

```json
{
  "mcpServers": {
    "gaku-autotools": {
      "command": "python",
      "args": ["<path-to-GakuAutoTools>/python/gaku_mcp_server.py"]
    }
  }
}
```

| 客户端 | 配置位置 / 命令 |
|---|---|
| Antigravity | `~/.gemini/config/mcp_config.json` |
| Claude Code | `claude mcp add gaku-autotools -- python <path-to-GakuAutoTools>/python/gaku_mcp_server.py` |
| Cursor | `~/.cursor/mcp.json` |
| Codex | `codex mcp add gaku-autotools -- python <path-to-GakuAutoTools>/python/gaku_mcp_server.py` |

编译源码、`-Deploy` 部署、环境变量、内置工作区 `skills/` 以及 `hiro-gakumas-hero`（`HIRO_DEVICE=gaku`）接入说明见 [docs/setup.zh-CN.md](docs/setup.zh-CN.md)。

也可以直接把这段话发给你的 AI 智能体让它自助检查并接入：

```text
帮我配置 GakuAutoTools（https://github.com/crested-ezios/GakuAutoTools）：
定位或克隆仓库，确认本机 Python 3.10+ 后运行 `python python/doctor.py` 检查插件状态，
再在 MCP 配置里添加名为 "gaku-autotools" 的 stdio 服务（command 为 "python"，
args 为 ["<仓库路径>/python/gaku_mcp_server.py"]）。完成后告诉我是否需要重启会话。
```

运行 `python python/doctor.py` 可随时一键体检路径、`GakuAutoTools.dll` SHA-256、`gakuloader.ini`、实时 `/tools` 注册与 `gakuloader.log`。

## 端到端全自动闭环：从游戏未启动到任务完成

配合 [Gaku-Mod-Tools/Mod-Directory](https://github.com/Gaku-Mod-Tools/Mod-Directory) 索引的可选社区第三方启动方案（如 [`Gakumas_Launcher`](https://github.com/a4nqi3n/Gakumas_Launcher)、[`gakumas-launcher`](https://github.com/i0rph/gakumas-launcher)），GakuAutoTools 能把「游戏还没开」到「任务交付并安全退出」串成一条无人值守闭环：

```text
[1. 冷启动拉起] ────▶ [2. 标题 → 干净主页] ────▶ [3. 执行目标流程 / 调试] ────▶ [4. 证据归档与退游]
gaku_launch_game       title_to_home 流程         home_to_dance_room /          repro_bundle / 差分图 /
(清理畸形分辨率残留    (自动处理无文本 Start、     gaku_call("motion.*") /       gaku_stop_game (WM_CLOSE
 并等待 /health 在线)    下载确认、登录与活动弹窗)   diag.* / hiro 设备接入)       温和退出优先)
```

在游戏尚未启动时，只需给智能体一句指令：

```text
启动游戏，进入 3 人舞蹈训练室采集一组前后帧对比和 3D 截图证据包，完成后关闭游戏。
```

智能体即可依次串联 `gaku_launch_game` → `gaku_flow_run("title_to_home")` → `gaku_flow_run("home_to_dance_room", {"run_repro": true})` → `gaku_stop_game`，全程无需手动打开 DMM 客户端、点选更新或关闭公告弹窗，也不会占用你的键鼠。

> **清晰解耦边界**：GakuAutoTools 本体不内置、不分发任何第三方启动器二进制文件或账号凭证。你可通过 `GAKU_LAUNCHER_PATH` 或 `gaku_launch_game(target_path=...)` 指向自己的启动器/快捷方式，或继续使用官方 DMM 启动后再接入。配置细节见 [docs/setup.zh-CN.md](docs/setup.zh-CN.md#可选冷启动启动器mod-directory)。

## 与其他方案对比

| | GakuAutoTools | 通用 Computer Use | Win32 / OCR 自动化脚本 |
|---|:-:|:-:|:-:|
| 不占物理鼠标与前台焦点 | ✅ 仅限 Unity 窗口线程虚拟输入 | ❌ 移动物理指针并抢占前台 | ⚠️ 经常移动窗口或被遮挡失效 |
| 窗口被遮挡仍可后台工作 | ✅ 进程内投递 + DXGI `Present` | ❌ 依赖可见前台画面 | ⚠️ `BitBlt` / `PrintWindow` 遮挡易黑屏 |
| 直接读取真实 UI 文本与节点 | ✅ `Il2CppUiProbe` 紧凑快照 | ❌ 每次全屏截图 | ⚠️ 依赖 OCR 识别易错字 |
| 打通 Motion / 截图 / 视频插件 | ✅ `gakuautotools.registry/v1` 动态调用 | ❌ 仅能点 UI | ❌ 仅能点 UI |

## 用法

```console
$ python python/doctor.py --json
$ python python/flow_runner.py list
$ python python/flow_runner.py run title_to_home
$ python python/flow_runner.py run home_to_dance_room --param run_repro=true
$ python python/repro_bundle.py --name btw_t69 --motion "Beyond the way" --time 69.25 --slot 0
```

| 工具 / CLI | 作用 |
|---|---|
| `gaku_ui_snapshot` / `probe_m0.py ui` | 按需输出去重后的可见 UI 文本、按钮、客户端坐标与可选 Unity 节点路径 |
| `gaku_tap_text` / `gaku_wait_for` | 语义点击（精确匹配 / 唯一性检查 / 图标偏移 / 后校验）与条件等待（场景、`topScreen`、`motion_ready`） |
| `gaku_capture_window` / `gaku_capture_diff` | 全窗口 PNG 落盘与零图片返回的双帧像素差分（保留 `frameSource` 与 `unityFrame` 元信息） |
| `gaku_trace` / `gaku_flow_run` / `gaku_flow_export` | 录制操作轨迹、反查原始 `tap(x,y)` 控件并一键导出为去脆弱化 `.flow.json` 与 `SKILL.md` |
| `doctor.py` / `repro_bundle.py` | 离线/在线安装自检，以及可分享复现证据包（`evidence.json`、`SUMMARY.md`、双帧图、3D 图、诊断读数） |
| `gaku_tools` / `gaku_call` / `gaku_<plugin>_*` | 动态映射 `GakuMotion`、`ScreenshotManager`、`VideoExporter` 注册工具并支持 `list_changed` |

完整 MCP 工具参数、HTTP 接口与 Flow DSL 语法见 [docs/tools.zh-CN.md](docs/tools.zh-CN.md) 与 [docs/flows.zh-CN.md](docs/flows.zh-CN.md)。

## 由你掌控与安全护栏

- **仅监听本地回环 + 可选鉴权**：HTTP 服务只绑定 `127.0.0.1`（默认端口 `17170`），支持 `X-Gaku-Token`。
- **高危操作自动拦截**：`tap_text` 与 `flow_runner` 内置拦截 `ジュエル`、`購入`、`課金`、`リタイア`、`放弃`、`清除全部缓存`、`删除本地数据`、`データ削除` 等危险标签（仅显式 `allow_danger=True` 放行）。
- **主线程超时取消与内存安全**：`MainThread.hpp` 通过原子 CAS 状态机与 `std::shared_ptr` 上下文管理主线程任务，超时待执行回调自动跳过且不会发生悬垂引用。
- **温和退游与异常分辨率清理**：`stop_game` 优先发 `WM_CLOSE` / `QuitGuard` 再强杀兜底；`launch_game` 启动前自动清理 Unity `Screenmanager` 横屏畸形注册表残留。
- **与普通玩家整合包隔离**：All-in-One 发行包不包含 `GakuAutoTools.dll`，避免影响普通玩家体验。

## 后台能力与插件组合

| 已加载插件组合 | 输入与 UI 树探针 | 后台抓帧 (`/frame.raw`) | 动态插件工具 (`gakuautotools.registry/v1`) |
|---|:-:|:-:|:-:|
| 仅 `GakuAutoTools` | ✅ | ✅ 懒加载 D3D12 `Present` | 仅基础 `base.*` 工具 |
| + `ScreenshotManager` | ✅ | ✅ 复用 `GakuAutoToolsFrameProviderV1` | ✅ 离屏截图与能力查询（如 `screenshot.*`） |
| + `GakuMotion` | ✅ | ✅ | ✅ 动作、舞台、编排、镜头与诊断工具（如 `motion.*`、`diag.*`） |
| + `VideoExporter` | ✅ | ✅ | ✅ 视频录制与导出工具（如 `video.*`） |

按解耦设计原则，GakuAutoTools 本身不维护外部插件的动态工具手册与业务约束：各外部插件通过 `gakuautotools.registry/v1` 自行注册工具与 JSON Schema，并在各自仓库中维护详细说明（例如 `GakuMotion/docs/MCP_TOOLS.md`）；运行时可随时调用 `gaku_tools`（或 `GET /tools`）查看当前已加载工具的实时 Schema。

## 故障排除

先运行 `python python/doctor.py` 检查环境，它不会点击任何界面，会自动核验目录、DLL 哈希、`gakuloader.ini`、实时 `/tools` 与 `gakuloader.log`。

- **连不上 `127.0.0.1:17170`**：确认游戏已通过 `GakuLoader`（`version.dll`）启动，且 `gakuloader.ini` 中 `GakuAutoTools.dll = true`。
- **切场景时遇到 HTTP `503`**：重资产加载期间 Unity 主线程可能短暂忙碌，`wait_for` 与 `ui_snapshot` 会安全重试，超时任务也会被原子取消。
- **接入 `hiro-gakumas-hero`（`HIRO_DEVICE=gaku`）异常**：确认关闭 `GakuLocalify.dll`（或执行 `python python/probe_m0.py profile hiro`）以保持日文原版 UI 识别。

更多细节见 [docs/setup.zh-CN.md](docs/setup.zh-CN.md)。

## 许可证

基于 [MIT 许可证](LICENSE) 开源。第三方接口与依赖说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
