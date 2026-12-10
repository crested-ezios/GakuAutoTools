# Action Trace、声明式 Flow 与 Skills

[← 返回 README](../README.zh-CN.md) | [English](flows.md) | **简体中文** | [日本語](flows.ja.md)

## 1. 工作流生命周期

1. **探索与录制（`gaku_trace`）**：`GakuAutoToolsClient.recorder` 会维护一个轻量级环形缓冲区来记录变更型操作，同时过滤内部的 `wait_for` / `tap_text` / `capture_diff` 轮询噪声。显式开启追踪（`gaku_trace(action="start")`）会在原始 `tap(x, y)` 调用前抓取 UI 状态快照，并将候选文本、偏移量、Unity 节点路径及归一化视口比例记录到 JSONL。
2. **导出与去脆弱化（`gaku_flow_export` / `python/flow_export.py`）**：
   - 当匹配到 UI 锚点时，将原始 `tap(x, y)` 转换为精确的 `tap_text`（+ `offset_x`/`offset_y`）或 `tap_node`；仅在不存在任何文本或节点时才回退至分辨率无关的 `tap_ratio`（`rawCoordinateFallback: true`）。
   - 跨场景切换时自动插入 `wait_for(active_scene=...)` 守卫，并将弹窗确认（`OK`、`确定`、`確定`、`閉じる`）转换为带 `optional` / `when` 条件保护的步骤。
   - 可选生成开箱即用的 Skill 包（`SKILL.md`、包装脚本 `scripts/run_<name>.py`、`<name>.flow.json`）。
3. **确定性重放（`gaku_flow_run` / `python/flow_runner.py`）**：无论强弱模型智能体，均可通过一条命令或单次 MCP 调用稳定重放，无需猜测 UI 坐标。

---

## 2. Flow JSON Schema（`schemaVersion: 1`）

```json
{
  "schemaVersion": 1,
  "name": "example_flow",
  "description": "Human-readable purpose",
  "baseSize": [541, 961],
  "params": {
    "motion_key": { "type": "string", "default": "Beyond the way" },
    "run_repro": { "type": "bool", "default": false }
  },
  "on_modals": [
    {
      "name": "dismiss_confirm",
      "when": { "ui_text_any": ["确定", "OK"] },
      "actions": [{ "action": "tap_text", "text": ["确定", "OK"], "exact": true }],
      "max_triggers": 2
    }
  ],
  "steps": [
    {
      "id": "step_1",
      "action": "wait_for",
      "active_scene": "home",
      "timeout_s": 30.0
    }
  ]
}
```

### 支持的步骤动作（Step Actions）

- `wait_for` — 支持单个 `ui_text` 或多语言别名列表 `ui_texts`、`ui_text_gone`、`active_scene`、`top_screen`、`motion_ready`、`actor_ready`、`physics_ready`、`delta_ticks`
- `tap_text` — 支持字符串 `text` 或多语言别名列表（如 `["拍摄", "撮影"]`）、`exact`、`index`、`offset_x`、`offset_y`、`require_unique`、`expected_scene`、`expected_top_screen`、`verify_after_ms`、`verify_text_gone`、`verify_scene_change`
- `tap_node` — 通过 Unity `path`/`node` 子串 + 可选 `label_any` 过滤定位可见 UI 元素
- `tap_ratio` / `tap` — 视口归一化坐标 `(rx, ry)`（`0.0..1.0`）或按 `baseSize` 缩放的像素回退
- `swipe_ratio` / `swipe` — 视口归一化 `(rx1, ry1, rx2, ry2)` 或按 `baseSize` 缩放的滑动
- `call_tool` — 调用任意注册表工具（`tool`、`arguments`、`ignore_not_found`）
- `capture_window` / `capture_diff` / `repro_bundle` — 内置截图与证据采集步骤
- `set_input_guard` / `fit_window` / `resize_window` / `assert` / `sleep`

### 通用步骤与守卫字段

- `when`：执行前评估的跳过条件（`active_scene`、`active_scene_not`、`top_screen`、`top_screen_not`、`ui_text`、`ui_text_any`、`ui_text_none`、`motion_ready`、`param_truthy`、`param_equals`、`prev_step_status`、`step_status`）
- `optional`：设为 `true` 时失败后继续执行后续 Flow 而非中止
- `retry` / `retry_delay_ms` / `post_wait_ms` / `modal_check`（默认 `true`）
- 占位符替换：`${param}` 支持递归解析；单独成值的 `"${param}"` 会保留 `int`/`float`/`bool`/`list` 原生类型。

---

## 3. 内置 Flows 与 Skills

- [`flows/title_to_home.flow.json`](../flows/title_to_home.flow.json) / [`skills/gakumas-title-to-home`](../skills/gakumas-title-to-home/SKILL.md)：从标题界面启动（等待 `TAP TO START`，以 `activate: true` 与空闲重试点击 `(0.5, 0.807)`），处理网络超时重试弹窗（`通信错误` / `FBR_ERR_TIMEOUT` → `是`），确认 `数据下载`，安全关闭 `LoginBonus` 及连续主页横幅弹窗，并验证进入 `HomeTopScreenPresenter`。
- [`flows/home_to_dance_room.flow.json`](../flows/home_to_dance_room.flow.json) / [`skills/gakumas-dance-room-repro`](../skills/gakumas-dance-room-repro/SKILL.md)：依次导航 主页 → 菜单 → 拍摄 → 偶像拍摄 → 3 人舞蹈训练室（`舞蹈训练室` / `ダンスレッスン室`），保留自定义偶像或在空槽时回退至 `随机设置`，等待 `motion_ready` + `actor_ready`，并可选执行 `repro_bundle`。
