# GakuAutoTools

`GakuLoader` ABI v1 自动化与调试桥接插件 + 进程外 Antigravity MCP Server + `hiro-gakumas-hero` Windows 设备驱动。

## 核心能力

1. **进程内虚拟输入 (`VirtualInput.hpp`)**：
   - 通过 `gakuloader.hooks` 仅在 **Unity 窗口线程**上按需伪装 `GetCursorPos` / `GetKeyState` / `GetAsyncKeyState`，隔离 `DesktopUi` / `Hotkeys` 等其它线程。
   - 向游戏窗口投递 `WM_MOUSEMOVE` / `WM_LBUTTONDOWN` / `WM_LBUTTONUP`，支持 `swipe` 末尾 `holdMs` 消惯性，无需移动游戏窗口或占用用户物理鼠标。
   - 支持进程内 `fit_window` / `resize`（9:16 自适应工作区，范围 `540x960` ~ `1080x1920`）与 `input_guard` 开关。
2. **只读 UI 树探针 (`Il2CppUiProbe.hpp`)**：
   - 不和 `GakuLocalify` 抢文本 setter Hook，在 Unity 主线程按需通过 `Transform` 树遍历当前激活 `Canvas`，读取可见 `TMP_Text` / `UnityEngine.UI.Text` / `Selectable` 的文本、节点路径、可交互状态及客户端矩形坐标（SEH POD 隔离，无数组元素解引用风险）。
3. **插件注册中心与可选底座解耦 (`ToolRegistry.hpp` / `gakuautotools.registry/v1` / `PresentCapture.hpp`)**：
   - 底座自身零业务头文件耦合，对外提供 `gakuautotools.registry/v1` 服务；`GakuMotion`、`ScreenshotManager`、`VideoExporter` 启动后惰性注册各自的 JSON 工具（`motion.*`、`diag.*`、`screenshot.*`、`video.*`）。
   - 未加载 `ScreenshotManager` 时，请求 `/frame.raw` 会懒加载自身 `IDXGISwapChain::Present` BackBuffer 抓帧（`PresentCapture.hpp`）；已加载时委托给 `ScreenshotManager` 的 `GakuAutoToolsFrameProviderV1`，避免双重 Hook 冲突。
   - `MainThread.hpp` 对主线程任务使用原子状态机取消与 `shared_ptr` 持有参数/返回值，超时后待执行任务自动跳过且不会发生悬垂引用。
   - 注：面向普通玩家的 All-in-One 整合包保持不包含 `GakuAutoTools.dll`，创作者与测试者单独部署本插件即可。
4. **本地 HTTP 服务 (`HttpServer.hpp`)**：
   - 仅监听 `127.0.0.1`（默认端口 `17170`，可用 `GAKU_AUTOTOOLS_PORT` / `Configs/gaku.autotools/config.json` 覆盖，可选 `X-Gaku-Token`）。
5. **零第三方依赖 Python 客户端 / MCP Server / M0 探针 (`python/`)**：
   - `python/client.py`：纯标准库 HTTP 客户端（含纯 Python PNG 编码与像素差分，`numpy`/`Pillow`/`cv2` 存在时自动加速，缺包也能运行）+ `maafw`/`GDI` 2D 抓图兜底 + `gakuloader.ini` 配置切换 + 环境变量/实机状态动态路径发现（`GAKU_GAME_ROOT`、`GAKU_LOADER_ROOT`、`GAKU_LOADER_INI`、`GAKU_LOADER_LOG`、`GAKU_LAUNCHER_PATH`、`GAKU_AUTOTOOLS_CAPTURES`）。
   - `python/gaku_mcp_server.py`：真·零第三方依赖的标准 stdio MCP Server，通过 `/tools` 动态发现插件工具，支持 `notifications/tools/list_changed` 变更通知，截图仅返回落盘 PNG 路径。
   - `python/probe_m0.py`：M0 实机验证 CLI。

## 构建与测试

```powershell
# 编译 DLL 并运行离线宿主测试（不修改游戏目录）
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Target All

# 仅在确认需要部署到 F:\Games\gakumas\GakuLoader\plugins 时加 -Deploy
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Target Runtime -Deploy

# 运行 Python 客户端与 MCP Server 测试
python -m unittest discover -s python -p "test_*.py" -v
```

## M0 实机探针用法

```powershell
python python\probe_m0.py status
python python\probe_m0.py ui
python python\probe_m0.py tap 360 640
python python\probe_m0.py swipe 360 900 360 300 --hold-ms 300
python python\probe_m0.py capture --out captures\shot.png
python python\probe_m0.py fit
python python\probe_m0.py guard on
```

## 首次安装自检与 Motion 复现证据包

```powershell
# 跨机首装 / 插件激活自检（纯 Python 标准库，可输出 JSON）
python python\doctor.py
python python\doctor.py --json

# 固定曲目、时间点、槽位采集可交接证据包（含 evidence.json、SUMMARY.md、双帧 PNG、3D 截图与诊断读数）
python python\repro_bundle.py --name btw_t69 --motion "Beyond the way" --time 69.25 --slot 0 --delay-ms 500 --note "physics check"
```

## 接入 `hiro-gakumas-hero` 新设备层

```powershell
$env:HIRO_DEVICE = "gaku"
$env:HIRO_RUNTIME = "own"
# 跑 hiro 时注意通过 gakuloader.ini 关闭 GakuLocalify.dll 以保持日文原版画面
```
