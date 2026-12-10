# MCP 工具与本地 HTTP 接口参考

[← 返回 README](../README.zh-CN.md) | [English](tools.md) | **简体中文** | [日本語](tools.ja.md)

## 1. 静态 MCP 工具（`python/gaku_mcp_server.py`）

| 工具 | 关键参数 | 行为说明 |
|---|---|---|
| `gaku_launch_game` | `target_path?`, `wait_s=60`, `profile?`, `ini_path?`, `cleanup_registry=true`, `keep_bottom?`, `mute?` | 切换 `gakuloader.ini`（`debug` / `hiro`），可选清理横屏 `Screenmanager` 注册表残留，启动游戏（可选以不抢焦点的 `HWND_BOTTOM` 置底及 WASAPI 静音启动），并等待 `/health` 就绪 |
| `gaku_stop_game` | `wait_s=10`, `force=false`, `force_fallback=true`, `cleanup_registry=true`, `process_name="gakumas.exe"` | 优先尝试温和退出（`WM_CLOSE` / `QuitGuard`），当 `force_fallback=true` 时可选回退至 `taskkill /F`，可选清理 Unity `Screenmanager` 残留，并等待进程下线 |
| `gaku_status` | `{}` | 查询 `/status`（`runtimeReady`、`windowFound`、`clientWidth/Height`、`frameProvider`、`presentCapture` 与解析后的路径） |
| `gaku_game_state` | `{}` | 读取原生场景、`mode`、Live 播放状态、主时间轴时间与角色列表 |
| `gaku_ui_snapshot` | `filter=""`, `include_buttons=false`, `compact=true`, `limit=80`, `include_paths=false`, `include_rect=false`, `include_offscreen=false`, `timeout_ms?` | 读取可见激活 `Canvas` 的文本与 `Selectable` 控件；紧凑模式会自动去重并精简路径 |
| `gaku_tap` | `x`, `y`, `hold_ms=60`, `activate=false`, `wait_ms=0` | 在客户端坐标 `(x, y)` 处发送进程内虚拟光标点击 |
| `gaku_tap_text` | `text`, `exact=false`, `index=0`, `offset_x=0`, `offset_y=0`, `hold_ms=60`, `activate=false`, `wait_ms=0`, `allow_danger=false`, `require_unique=false`, `expected_scene=""`, `expected_top_screen=""`, `verify_after_ms=0`, `verify_text_gone=false`, `verify_scene_change=false` | 按文本定位 UI 元素（精确匹配优先于部分匹配），执行危险标签拦截，点击（含偏移量），并可选验证点击后的 UI/场景切换 |
| `gaku_wait_for` | `active_scene=""`, `top_screen=""`, `ui_text=""`, `live_state?`, `motion_ready?`, `actor_ready?`, `physics_ready?`, `delta_ticks=0`, `timeout_s=15`, `poll_ms=400` | 轮询等待直至场景、`topScreen`、文本、原生 Live 状态、`GakuMotion`、角色、物理或 Tick 进度满足条件 |
| `gaku_swipe` | `x1`, `y1`, `x2`, `y2`, `duration_ms=300`, `hold_ms=0`, `fps=60`, `activate=false` | 发送虚拟光标滑动，可通过终点 `hold_ms` 抑制滚动惯性 |
| `gaku_set_input_guard` | `enabled` | 在自动化会话期间屏蔽 Unity 线程对物理 `VK_LBUTTON` 的轮询 |
| `gaku_set_window_guard` | `keep_bottom?`, `send_to_bottom=false`, `focus=false`, `ensure_taskbar=false`, `target="game"` | 控制 Unity/控制台/F1 面板的无焦点 `HWND_BOTTOM` 守卫、置底窗口、聚焦目标窗口或刷新任务栏注册 |
| `gaku_set_mute` | `muted` | 静音或取消静音属于 `gakumas.exe` 及其子进程的所有 WASAPI 音频会话 |
| `gaku_fit_window` | `width?`, `height?` | 将 Unity 客户端区域干净适配至 9:16 工作区（或显式调整大小） |
| `gaku_capture_window` | `output_dir?`, `name?`, `method="auto"` (`auto\|present\|maafw\|gdi`) | 将完整 2D+3D PNG 保存至磁盘并返回文件路径、尺寸、`frameSource` 与 `unityFrame` |
| `gaku_capture_diff` | `delay_ms=1000`, `threshold=10`, `method="auto"`, `rois?`, `save_images=false`, `output_dir?`, `name_prefix="diff"`, `require_same_source=false`, `include_motion_context=false` | 采集两帧并返回数值 `meanAbsDiff` / `maxAbsDiff` / `gtThresholdPct` 及帧来源元数据 |
| `gaku_doctor` | `game_root?`, `ini_path?`, `log_path?` | 执行纯标准库环境、`gakuloader.ini`、DLL 哈希、`/tools` 与 `gakuloader.log` 检查 |
| `gaku_repro_bundle` | `output_dir?`, `name?`, `motion_key?`, `time_seconds?`, `slot_index?`, `pause=true`, `delay_ms=500`, `threshold=10`, `method="present"`, `rois?`, `capture_3d=true`, `include_face=true`, `include_burst=true`, `note?`, `settle_ms=400` | 采集同步的 Motion/Physics/Face/Burst 诊断读数、配对窗口 PNG、可选 3D 截图、`evidence.json`、`SUMMARY.md` 与 `replayCommand` |
| `gaku_log_tail` | `lines=40`, `pattern=""`, `log_path?` | 读取 `gakuloader.log` 末尾行，支持可选正则/子串过滤 |
| `gaku_tools` | `owner?` | 从 `/tools` 列出所有原生及插件注册的工具 |
| `gaku_call` | `name`, `arguments?` | 按注册名直接调用任意注册表工具 |
| `gaku_trace` | `action` (`status\|start\|stop\|recent\|clear`), `session_name="trace"`, `output_path?`, `capture_snapshots=true`, `clear_buffer=false`, `limit=40`, `include_errors=true` | 管理 Action Trace 录制与 JSONL 持久化 |
| `gaku_flow_list` | `{}` | 列出可发现的 `*.flow.json` 工作流 |
| `gaku_flow_run` | `flow`, `params?`, `capture_on_fail=true`, `dry_run=false` | 执行或试运行带弹窗守卫与失败快照的声明式 Flow |
| `gaku_flow_export` | `name`, `description=""`, `limit=60`, `trace_path?`, `output_flow_path?`, `export_skill=false`, `skill_root_dir?`, `include_errors=false` | 将录制的 Action Trace 导出为去脆弱化的 `.flow.json` 与可选 Antigravity Skill |

---

## 2. 动态插件工具（`gakuautotools.registry/v1`）

插件通过调用 `GakuAutoToolsRegistryV1::registerTool`（`include/GakuAutoToolsRegistry.h`）进行注册。`gaku_mcp_server.py` 会自动将每个非 `base.*` 工具暴露为 `gaku_<sanitized_name>`（并提供别名 `screenshot.capture_3d` → `gaku_screenshot_3d`），并在插件加载或卸载时发出 `notifications/tools/list_changed` 通知。

由于 GakuAutoTools 作为与插件解耦的宿主注册中心运行，**GakuAutoTools 不维护外部插件动态工具的手册或约束文档**。各插件自行负责并维护各自注册工具的参数语义与运行时边界（例如 `GakuMotion` 在其自身仓库中维护 `docs/MCP_TOOLS.md` 与 `docs/CONTROL_API_V1.md`）；运行时可调用 `gaku_tools`（或 `GET /tools`）查看实时的工具名称、描述与 `inputSchema` 定义。

`python/client.py` 中的默认安全规则：除非显式传入 `allow_danger=True`，否则 `DANGER_KEYWORDS` 会拦截匹配 `ジュエル`、`購入`、`課金`、`有償`、`宝石`、`破棄`、`リタイア`、`放弃`、`重置`、`清除缓存`、`清除全部缓存`、`删除本地数据` 与 `データ削除` 的 `tap_text` 和 `tap_node` 调用。

---

## 3. 原生 HTTP 接口（`127.0.0.1:17170`）

当配置了非空令牌时，所有路由均会校验可选请求头 `X-Gaku-Token`。

- `GET /health` — 轻量级在线/窗口/运行时就绪检查（`ticks`、`clientWidth`、`clientHeight`）
- `GET /status` — 扩展运行时状态（`toolCount`、`frameProvider`、`presentCapture`）
- `GET /game/state` — 在 Unity 主线程读取原生场景与 Live 状态快照
- `GET /tools` — 已注册工具的 JSON 列表（`owner`、`name`、`description`、`inputSchema`、`executionThread`）
- `POST /call` — 请求体 `{"name": "...", "arguments": {...}}`；按工具要求派发到 `AnyThread` 或 Unity 主线程（`main`）
- `GET /ui/snapshot` — 查询参数 `filter`、`includeButtons`（`0|1`）、`timeoutMs`（`500..10000`）
- `POST /input/tap` — 请求体 `{"x": int, "y": int, "holdMs": int, "activate": bool}`
- `POST /input/swipe` — 请求体 `{"x1": int, "y1": int, "x2": int, "y2": int, "durationMs": int, "holdMs": int, "fps": int, "activate": bool}`
- `POST /input/guard` — 请求体 `{"enabled": bool}`
- `POST /window/guard` — 请求体 `{"keepBottom"?: bool, "sendToBottom"?: bool, "focus"?: bool, "ensureTaskbar"?: bool, "target"?: "game|panel|console"}`
- `POST /audio/mute` — 请求体 `{"muted": bool}`
- `POST /window/fit` / `POST /window/resize` — 9:16 窗口适配或显式指定 `{"width": int, "height": int}`
- `GET /frame.raw`（旧版别名 `GET /frame/bgr`）— 查询参数 `width`、`height`；返回原始 BGR24 字节流及响应头 `X-Frame-Width`、`X-Frame-Height`、`X-Frame-Format: bgr24`、`X-Unity-Frame` 与 `X-Frame-Source`（`present` 或如 `screenshotmanager` 等 Provider 名称）

### 原生游戏状态说明

`activeScene` 为 Unity 当前激活场景名。当存在原生 Live 组件时，`mode` 为 `live` 或 `panorama_live`；在其他场景下，`mode` 在可用时取顶层界面的运行时类名。

`live.state` 取值包括 `inactive`、`not_started`、`playing`、`paused`、`ended` 或 `unknown`。Campus 播放状态可能与代表 Unity Director 原始 `PlayState` 的 `live.directorState` 不同。`live.timelineSeconds` 与 `live.durationSeconds` 来自主 Director；缺失观测值用 `null` 表示。若存在多个无法消歧的 Live 控制器，状态为 `unknown` 且时间轴字段为 `null`。

`actorSource` 在已绑定的 Live 阵容时为 `liveBinder`，在游戏全局角色注册表时为 `runtimeRegistry`。`actors` 在可用时包含控制器名称、Unity 实例 ID、角色索引、角色 ID 与激活标志。实例 ID 仅在当前角色生命周期内有效；已知空列表为 `[]`，不可用列表为 `null`。

可配合 `gaku_wait_for` 的 `live_state` 参数等待 `playing` 或 `ended` 等原生状态。这些读取操作不会移动光标、请求前台激活或改变 Live 播放状态。
