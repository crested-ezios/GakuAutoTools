# GakuAutoTools

`GakuLoader` ABI v1 自动化与调试桥接插件 + 零第三方依赖 stdio MCP Server + 声明式 Flow 回放 / 证据采集工具链。

`GakuAutoTools.dll` 自身**零业务插件硬依赖**，通过 `gakuautotools.registry/v1` 服务反向汇聚 `GakuMotion`、`ScreenshotManager`、`VideoExporter` 等业务插件能力，并对外提供本地 `127.0.0.1` HTTP + 二进制 `/frame.raw` 与动态发现 MCP 接口。

```
  [Antigravity / Claude / Codex / Cursor]          [hiro-gakumas-hero / 外部脚本]
                   │                                           │
        stdio MCP (python/gaku_mcp_server.py)         python/client.py / flows
                   └─────────────────────┬─────────────────────┘
                                         │ 127.0.0.1:17170 HTTP
                                         │ · GET /tools, POST /call
                                         │ · GET /ui/snapshot, POST /input/*
                                         │ · GET /frame.raw (二进制 BGR24 帧)
                                         ▼
                           ┌───────────────────────────┐
                           │     GakuAutoTools.dll     │
                           │ · VirtualInput (线程隔离)  │
                           │ · Il2CppUiProbe (只读UI树) │
                           │ · PresentCapture (懒加载)  │
                           │ · ToolRegistry (registry/v1)
                           └─────────────▲─────────────┘
                                         │ queryService("gakuautotools.registry/v1")
                      ┌──────────────────┼──────────────────┐
             [GakuMotion.dll]   [ScreenshotManager]   [VideoExporter]
```

## 核心能力

1. **进程内虚拟输入 (`src/VirtualInput.hpp`)**：
   - 通过 `gakuloader.hooks` 仅在 **Unity 窗口线程**上按需伪装 `GetCursorPos` / `GetKeyState` / `GetAsyncKeyState`，不劫持物理鼠标、不强制抢占前台焦点。
   - 支持 `tap`、`swipe`（末尾 `holdMs` 消惯性）、`fit_window` / `resize`（9:16 自适应工作区）与 `input_guard`。
2. **只读 UI 树探针 (`src/Il2CppUiProbe.hpp`)**：
   - 不与 `GakuLocalify` 抢文本 setter Hook，在 Unity 主线程按需遍历当前激活 `Canvas`，读取可见 `TMP_Text` / `Text` / `Selectable` 的文本、节点路径、可交互状态及客户端矩形坐标（SEH POD 隔离）。
3. **插件注册中心与懒加载抓帧 (`src/ToolRegistry.hpp` / `src/PresentCapture.hpp`)**：
   - 业务插件启动后通过 `include/GakuAutoToolsRegistry.h`（`gakuautotools.registry/v1`）注册 JSON 工具与 `inputSchema`。
   - `/frame.raw` 已加载 `ScreenshotManager` 时委托其 `GakuAutoToolsFrameProviderV1`；未加载时懒挂载 D3D12 `IDXGISwapChain::Present` 抓帧，避免双重 Hook 冲突。
   - `src/MainThread.hpp` 对主线程任务使用原子状态机超时取消与 `std::shared_ptr` 上下文，超时待执行任务自动跳过且不会发生悬垂引用。
   - 注：面向普通玩家的 All-in-One 整合包不包含 `GakuAutoTools.dll`，创作者与开发者按需单独部署即可。
4. **真·零第三方依赖 Python 客户端与 MCP Server (`python/`)**：
   - 全部核心脚本仅依赖 Python 3.10+ 标准库（无必须安装的 `pip` 包；`numpy`/`Pillow`/`cv2` 存在时自动加速，缺失时自动走纯标准库 PNG 编码、Win32 GDI 抓图与像素差分）。
   - 支持环境变量与实机状态动态发现路径：`GAKU_AUTOTOOLS_PORT`、`GAKU_AUTOTOOLS_TOKEN`、`GAKU_GAME_ROOT`、`GAKU_LOADER_ROOT`、`GAKU_LOADER_PLUGINS`、`GAKU_LOADER_INI`、`GAKU_LOADER_LOG`、`GAKU_LAUNCHER_PATH`、`GAKU_AUTOTOOLS_CAPTURES`。

---

## MCP 快速接入

1. 构建或部署 `GakuAutoTools.dll` 至游戏目录 `<game>/GakuLoader/plugins/`。
2. 参考 [mcp_config.example.json](mcp_config.example.json)，将配置写入客户端 MCP 配置（如 `~/.gemini/config/mcp_config.json`）：

```json
{
  "mcpServers": {
    "gaku-autotools": {
      "command": "python",
      "args": [
        "<path-to-GakuAutoTools>/python/gaku_mcp_server.py"
      ],
      "env": {
        "GAKU_AUTOTOOLS_PORT": "17170",
        "GAKU_GAME_ROOT": "<optional-path-to-gakumas-folder>"
      }
    }
  }
}
```

### MCP 内置工具一览

| 类别 | 工具名 | 说明 |
| :--- | :--- | :--- |
| 生命周期与状态 | `gaku_launch_game` / `gaku_stop_game` / `gaku_status` | 启停游戏（支持 `debug`/`hiro` 配置切换、退前温和退出与 `Screenmanager` 异常注册表清理）、查询在线与窗口状态 |
| UI 探针与交互 | `gaku_ui_snapshot` / `gaku_tap` / `gaku_tap_text` / `gaku_swipe` / `gaku_wait_for` | 默认紧凑去重 UI 快照；`tap_text` 内置不可逆危险标签拦截（`ジュエル`/`購入`/`清除全部缓存`/`删除本地数据` 等）、精确匹配、唯一性检查与前后状态校验 |
| 窗口与视觉验收 | `gaku_fit_window` / `gaku_set_input_guard` / `gaku_capture_window` / `gaku_capture_diff` | 窗口缩放、输入保护、落盘 PNG 抓图（不返回 Base64）与纯数值双帧像素差分（保留 `frameSource`/`unityFrame`） |
| 诊断与证据包 | `gaku_doctor` / `gaku_repro_bundle` / `gaku_log_tail` | 安装/运行时自检、Motion 一键复现证据包采集、`gakuloader.log` 尾行检索 |
| 录制与流程回放 | `gaku_trace` / `gaku_flow_list` / `gaku_flow_run` / `gaku_flow_export` | 动作轨迹录制（原始坐标自动反查 UI 节点）、声明式 `.flow.json` 执行与去脆弱化 Skill 导出 |
| 插件扩展发现 | `gaku_tools` / `gaku_call` / 动态 `gaku_<plugin>_*` | 通过 `/tools` 动态映射已加载插件工具并在集合变更时发送 `notifications/tools/list_changed` |

> 可选 Agent Skills：仓库 [`skills/`](skills/) 目录随附 `gakumas-title-to-home` 与 `gakumas-dance-room-repro` 两个可跨机复用的 Skill（封装 [`flows/`](flows/)），复制到工作区 `.agents/skills/` 即可被 Antigravity 自动发现。

---

## 构建、部署与测试

```powershell
# 编译 Release x64 DLL 并运行离线宿主测试（缺失兄弟仓库时自动跳过契约 header 校验）
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Target All

# 部署 DLL 到游戏目录（自动探测或通过 -DeployDir / $env:GAKU_LOADER_PLUGINS 指定）
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Target Runtime -Deploy
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Target Runtime -Deploy -DeployDir "<path-to-GakuLoader>\plugins"

# 运行零第三方依赖 Python 单元测试（含屏蔽 numpy/PIL/cv2 的纯标准库回归）
python -m unittest discover -s python -p "test_*.py" -v
```

---

## 常用 CLI 工具

```powershell
# 1. 跨机安装与运行时自检
python python\doctor.py
python python\doctor.py --json

# 2. Motion 复现证据包（生成 evidence.json、SUMMARY.md、t0/t1 双帧 PNG、3D 截图与诊断读数）
python python\repro_bundle.py --name btw_t69 --motion "Beyond the way" --time 69.25 --slot 0 --delay-ms 500 --note "physics check"

# 3. 声明式 Flow 列表与回放
python python\flow_runner.py list
python python\flow_runner.py run title_to_home --dry-run
python python\flow_runner.py run home_to_dance_room --param run_repro=true

# 4. M0 实机底层探针
python python\probe_m0.py status
python python\probe_m0.py ui
python python\probe_m0.py profile debug
```

## 接入 `hiro-gakumas-hero`

```powershell
$env:HIRO_DEVICE = "gaku"
$env:HIRO_RUNTIME = "own"
# 跑 hiro 时注意通过 gakuloader.ini 关闭 GakuLocalify.dll 以保持日文原版画面
```
