# Action Trace・宣言的 Flow・Skills

[← README に戻る](../README.ja.md) | [English](flows.md) | [简体中文](flows.zh-CN.md) | **日本語**

## 1. ワークフローのライフサイクル

1. **探索と記録（`gaku_trace`）**：`GakuAutoToolsClient.recorder` は内部の `wait_for` / `tap_text` / `capture_diff` によるポーリングノイズを除外しつつ、状態を変更する操作を軽量なリングバッファに記録します。明示的なトレース（`gaku_trace(action="start")`）を開始すると、生の `tap(x, y)` 呼び出し前に UI 状態のスナップショットを取得し、候補テキスト、オフセット、Unity ノードパス、正規化ビューポート比率を JSONL に記録します。
2. **エクスポートと堅牢化（`gaku_flow_export` / `python/flow_export.py`）**：
   - UI アンカーが一致した場合は、生の `tap(x, y)` を正確な `tap_text`（+ `offset_x`/`offset_y`）または `tap_node` に変換し、テキストやノードが存在しない場合にのみ解像度非依存の `tap_ratio`（`rawCoordinateFallback: true`）へフォールバックします。
   - シーン遷移をまたぐ箇所へ `wait_for(active_scene=...)` ガードを挿入し、ポップアップ確認（`OK`、`确定`、`確定`、`閉じる`）を `optional` / `when` ガード付きステップに変換します。
   - 任意で即座に利用可能な Skill バンドル（`SKILL.md`、ラッパー `scripts/run_<name>.py`、`<name>.flow.json`）を出力します。
3. **決定論的リプレイ（`gaku_flow_run` / `python/flow_runner.py`）**：強力なモデルでも軽量なモデルでも、UI 座標を推測することなく 1 つのコマンドまたは 1 回の MCP 呼び出しで再生できます。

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

### サポートされるステップアクション

- `wait_for` — 単一の `ui_text` またはローカライズ別名リスト `ui_texts`、`ui_text_gone`、`active_scene`、`top_screen`、`motion_ready`、`actor_ready`、`physics_ready`、`delta_ticks` をサポート
- `tap_text` — 文字列 `text` またはローカライズ別名リスト（例：`["拍摄", "撮影"]`）、`exact`、`index`、`offset_x`、`offset_y`、`require_unique`、`expected_scene`、`expected_top_screen`、`verify_after_ms`、`verify_text_gone`、`verify_scene_change` を指定可能
- `tap_node` — Unity の `path`/`node` 部分文字列 + 任意の `label_any` フィルタで可視 UI 要素を特定
- `tap_ratio` / `tap` — ビューポート正規化座標 `(rx, ry)`（`0.0..1.0`）または `baseSize` スケーリングによるピクセルフォールバック
- `swipe_ratio` / `swipe` — ビューポート正規化 `(rx1, ry1, rx2, ry2)` または `baseSize` スケーリングによるスワイプ
- `call_tool` — 任意のレジストリツールを呼び出し（`tool`、`arguments`、`ignore_not_found`）
- `capture_window` / `capture_diff` / `repro_bundle` — 組み込みのキャプチャ・証跡収集ステップ
- `set_input_guard` / `fit_window` / `resize_window` / `assert` / `sleep`

### 共通ステップ・ガードフィールド

- `when`：実行前に評価されるスキップ条件（`active_scene`、`active_scene_not`、`top_screen`、`top_screen_not`、`ui_text`、`ui_text_any`、`ui_text_none`、`motion_ready`、`param_truthy`、`param_equals`、`prev_step_status`、`step_status`）
- `optional`：`true` の場合、失敗してもフローを中断せず続行
- `retry` / `retry_delay_ms` / `post_wait_ms` / `modal_check`（デフォルト `true`）
- プレースホルダー展開：`${param}` は再帰的に展開され、単一トークンとしての `"${param}"` は `int`/`float`/`bool`/`list` 型を保持します。

---

## 3. 同梱 Flow と Skills

- [`flows/title_to_home.flow.json`](../flows/title_to_home.flow.json) / [`skills/gakumas-title-to-home`](../skills/gakumas-title-to-home/SKILL.md)：タイトル画面から起動（`TAP TO START` を待機し、`activate: true` とアイドルリトライ付きで `(0.5, 0.807)` をタップ）、通信タイムアウト再試行ポップアップ（`通信错误` / `FBR_ERR_TIMEOUT` → `是`）を処理し、`数据下载` を確認して `LoginBonus` および連続するホームバナーを安全に閉じ、`HomeTopScreenPresenter` への遷移を検証します。
- [`flows/home_to_dance_room.flow.json`](../flows/home_to_dance_room.flow.json) / [`skills/gakumas-dance-room-repro`](../skills/gakumas-dance-room-repro/SKILL.md)：ホーム → メニュー → 撮影 → アイドル撮影 → 3 人ダンスレッスン室（`舞蹈训练室` / `ダンスレッスン室`）へ遷移し、カスタムアイドル設定を保持するか空スロット時は `随机设置` にフォールバックし、`motion_ready` + `actor_ready` を待機して、任意で `repro_bundle` を実行します。
