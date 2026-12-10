# Action Trace, Declarative Flows & Skills

[← Back to README](../README.md) | **English** | [简体中文](flows.zh-CN.md) | [日本語](flows.ja.md)

## 1. Workflow Lifecycle

1. **Explore & Record (`gaku_trace`)**: `GakuAutoToolsClient.recorder` keeps a lightweight ring buffer of mutating actions while filtering internal `wait_for` / `tap_text` / `capture_diff` polling noise. Starting explicit tracing (`gaku_trace(action="start")`) snapshots UI state before raw `tap(x, y)` calls to record candidate text, offset, Unity node path, and normalized viewport ratios into JSONL.
2. **Export & De-brittle (`gaku_flow_export` / `python/flow_export.py`)**:
   - Converts raw `tap(x, y)` into exact `tap_text` (+ `offset_x`/`offset_y`) or `tap_node` when UI anchors matched, falling back to resolution-independent `tap_ratio` (`rawCoordinateFallback: true`) only when no text/node exists.
   - Inserts `wait_for(active_scene=...)` guards across scene changes and converts popup confirmations (`OK`, `确定`, `確定`, `閉じる`) into `optional` / `when` guarded steps.
   - Optionally writes a ready-to-use Skill bundle (`SKILL.md`, wrapper `scripts/run_<name>.py`, `<name>.flow.json`).
3. **Replay Deterministically (`gaku_flow_run` / `python/flow_runner.py`)**: Any strong or weak agent invokes one command or one MCP call without guessing UI coordinates.

---

## 2. Flow JSON Schema (`schemaVersion: 1`)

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

### Supported Step Actions

- `wait_for` — Supports single `ui_text` or localized alias list `ui_texts`, `ui_text_gone`, `active_scene`, `top_screen`, `motion_ready`, `actor_ready`, `physics_ready`, `delta_ticks`
- `tap_text` — Accepts `text` string or localized alias list (e.g., `["拍摄", "撮影"]`), `exact`, `index`, `offset_x`, `offset_y`, `require_unique`, `expected_scene`, `expected_top_screen`, `verify_after_ms`, `verify_text_gone`, `verify_scene_change`
- `tap_node` — Locates visible UI element by Unity `path`/`node` substring + optional `label_any` filter
- `tap_ratio` / `tap` — Viewport-normalized `(rx, ry)` (`0.0..1.0`) or `baseSize`-scaled pixel fallback
- `swipe_ratio` / `swipe` — Viewport-normalized `(rx1, ry1, rx2, ry2)` or `baseSize`-scaled swipe
- `call_tool` — Invokes any registry tool (`tool`, `arguments`, `ignore_not_found`)
- `capture_window` / `capture_diff` / `repro_bundle` — Built-in capture & evidence steps
- `set_input_guard` / `fit_window` / `resize_window` / `assert` / `sleep`

### Common Step & Guard Fields

- `when`: Skip condition evaluated before execution (`active_scene`, `active_scene_not`, `top_screen`, `top_screen_not`, `ui_text`, `ui_text_any`, `ui_text_none`, `motion_ready`, `param_truthy`, `param_equals`, `prev_step_status`, `step_status`)
- `optional`: Continue flow instead of failing when `true`
- `retry` / `retry_delay_ms` / `post_wait_ms` / `modal_check` (`true` by default)
- Placeholder substitution: `${param}` resolves recursively; exact single-token `"${param}"` preserves `int`/`float`/`bool`/`list` types.

---

## 3. Bundled Flows & Skills

- [`flows/title_to_home.flow.json`](../flows/title_to_home.flow.json) / [`skills/gakumas-title-to-home`](../skills/gakumas-title-to-home/SKILL.md): Boots from Title (waits for `TAP TO START`, taps `(0.5, 0.807)` with `activate: true` and idle retries), handles network timeout retry popups (`通信错误` / `FBR_ERR_TIMEOUT` → `是`), confirms `数据下载`, dismisses `LoginBonus` & consecutive Home banners safely, and verifies `HomeTopScreenPresenter`.
- [`flows/home_to_dance_room.flow.json`](../flows/home_to_dance_room.flow.json) / [`skills/gakumas-dance-room-repro`](../skills/gakumas-dance-room-repro/SKILL.md): Navigates Home → Menu → Photography → Idol Photography → 3-person Dance Practice Room (`舞蹈训练室` / `ダンスレッスン室`), preserves custom idols or falls back to `随机设置` when empty, waits for `motion_ready` + `actor_ready`, and optionally runs `repro_bundle`.
