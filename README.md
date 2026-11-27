# GakuAutoTools

`GakuLoader` ABI v1 自动化与调试桥接插件 + 进程外 Antigravity MCP Server + `hiro-gakumas-hero` Windows 设备驱动。

## 核心能力

1. **进程内虚拟输入 (`VirtualInput.hpp`)**：
   - 通过 `gakuloader.hooks` 仅在 **Unity 窗口线程**上按需伪装 `GetCursorPos` / `GetKeyState` / `GetAsyncKeyState`，隔离 `DesktopUi` / `Hotkeys` 等其它线程。
   - 向游戏窗口投递 `WM_MOUSEMOVE` / `WM_LBUTTONDOWN` / `WM_LBUTTONUP`，支持 `swipe` 末尾 `holdMs` 消惯性，无需移动游戏窗口或占用用户物理鼠标。
   - 支持进程内 `fit_window` / `resize`（9:16 自适应工作区，范围 `540x960` ~ `1080x1920`）与 `input_guard` 开关。
2. **只读 UI 树探针 (`Il2CppUiProbe.hpp`)**：
   - 不和 `GakuLocalify` 抢文本 setter Hook，在 Unity 主线程按需通过 `Transform` 树遍历当前激活 `Canvas`，读取可见 `TMP_Text` / `UnityEngine.UI.Text` / `Selectable` 的文本、节点路径、可交互状态及客户端矩形坐标（SEH POD 隔离，无数组元素解引用风险）。
3. **同生态服务桥接 (`ServiceBridge.hpp`)**：
   - 惰性查询 `GakuMotion`（`control/v0`、`actor/v1`、`clock/v1`、`scene-nodes/v1`、`Physics/Face` 诊断）和 `ScreenshotManager`（`screenshotmanager.capture/v1` 的 3D 文件截图与 `armPresentCapture`/`consumePresentCapture` BackBuffer 截帧）。
   - 未加载 `GakuMotion.dll` 或 `ScreenshotManager.dll`（例如纯日文 `hiro` 自动化模式）时优雅降级。
4. **本地 HTTP 服务 (`HttpServer.hpp`)**：
   - 仅监听 `127.0.0.1`（默认端口 `17170`，可用 `GAKU_AUTOTOOLS_PORT` / `Configs/gaku.autotools/config.json` 覆盖，可选 `X-Gaku-Token`）。
5. **进程外 Python 客户端 / MCP Server / M0 探针 (`python/`)**：
   - `python/client.py`：HTTP 客户端 + `maafw`/`GDI` 2D 抓图兜底 + `gakuloader.ini` 配置切换（`debug` / `hiro`）+ 游戏拉起。
   - `python/gaku_mcp_server.py`：零第三方依赖的标准 stdio MCP Server，截图仅返回落盘 PNG 路径。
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

## 接入 `hiro-gakumas-hero` 新设备层

```powershell
$env:HIRO_DEVICE = "gaku"
$env:HIRO_RUNTIME = "own"
# 跑 hiro 时注意通过 gakuloader.ini 关闭 GakuLocalify.dll 以保持日文原版画面
```
