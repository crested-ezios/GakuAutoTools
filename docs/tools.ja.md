# MCP ツール・ローカル HTTP リファレンス

[← README に戻る](../README.ja.md) | [English](tools.md) | [简体中文](tools.zh-CN.md) | **日本語**

## 1. 静的 MCP ツール（`python/gaku_mcp_server.py`）

| ツール | 主な引数 | 動作 |
|---|---|---|
| `gaku_launch_game` | `target_path?`, `wait_s=60`, `profile?`, `ini_path?`, `cleanup_registry=true`, `keep_bottom?`, `mute?` | `gakuloader.ini`（`debug` / `hiro`）を切り替え、必要に応じて横画面 `Screenmanager` レジストリ残留を削除し、ゲームを起動（任意でフォーカス奪取なしの `HWND_BOTTOM` 最背面維持や WASAPI ミュートを適用）して `/health` を待機 |
| `gaku_stop_game` | `wait_s=10`, `force=false`, `force_fallback=true`, `cleanup_registry=true`, `process_name="gakumas.exe"` | まずグレースフル終了（`WM_CLOSE` / `QuitGuard`）を試行し、`force_fallback=true` の場合は任意で `taskkill /F` にフォールバック、必要に応じて Unity `Screenmanager` 残留を削除してオフラインを待機 |
| `gaku_status` | `{}` | `/status`（`runtimeReady`、`windowFound`、`clientWidth/Height`、`frameProvider`、`presentCapture`、解決済みパス）を照会 |
| `gaku_game_state` | `{}` | ネイティブシーン、`mode`、Live 再生状態、マスタータイムライン時刻、アクター一覧を取得 |
| `gaku_ui_snapshot` | `filter=""`, `include_buttons=false`, `compact=true`, `limit=80`, `include_paths=false`, `include_rect=false`, `include_offscreen=false`, `timeout_ms?` | 表示中のアクティブな `Canvas` テキストと `Selectable` コントロールを取得（コンパクトモードでは重複排除とパス短縮を実施） |
| `gaku_tap` | `x`, `y`, `hold_ms=60`, `activate=false`, `wait_ms=0` | クライアント座標 `(x, y)` へプロセス内仮想カーソルタップを送信 |
| `gaku_tap_text` | `text`, `exact=false`, `index=0`, `offset_x=0`, `offset_y=0`, `hold_ms=60`, `activate=false`, `wait_ms=0`, `allow_danger=false`, `require_unique=false`, `expected_scene=""`, `expected_top_screen=""`, `verify_after_ms=0`, `verify_text_gone=false`, `verify_scene_change=false` | テキストで UI 要素を特定し（完全一致を部分一致より優先）、危険ラベルガードを適用してタップ（+ オフセット）し、任意でタップ後の UI／シーン遷移を検証 |
| `gaku_wait_for` | `active_scene=""`, `top_screen=""`, `ui_text=""`, `live_state?`, `motion_ready?`, `actor_ready?`, `physics_ready?`, `delta_ticks=0`, `timeout_s=15`, `poll_ms=400` | シーン、`topScreen`、テキスト、ネイティブ Live 状態、`GakuMotion`、アクター、物理、または Tick 進行が条件を満たすまでポーリング待機 |
| `gaku_swipe` | `x1`, `y1`, `x2`, `y2`, `duration_ms=300`, `hold_ms=0`, `fps=60`, `activate=false` | 終端 `hold_ms` によりスクロール慣性を抑える仮想カーソルスワイプを送信 |
| `gaku_set_input_guard` | `enabled` | 自動化セッション中に Unity スレッドでの物理 `VK_LBUTTON` ポーリングを抑制 |
| `gaku_set_window_guard` | `keep_bottom?`, `send_to_bottom=false`, `focus=false`, `ensure_taskbar=false`, `target="game"` | Unity／コンソール／F1 パネルのフォーカス無し `HWND_BOTTOM` ガード制御、ウィンドウ最背面化、対象ウィンドウへのフォーカス、またはタスクバー登録の再適用 |
| `gaku_set_mute` | `muted` | `gakumas.exe` とその子プロセスに属するすべての WASAPI オーディオセッションをミュート／解除 |
| `gaku_fit_window` | `width?`, `height?` | Unity クライアント領域を 9:16 ワークエリアにきれいに合わせる（または明示的にリサイズ） |
| `gaku_capture_window` | `output_dir?`, `name?`, `method="auto"` (`auto\|present\|maafw\|gdi`) | 2D+3D 合成 PNG をディスクに保存し、ファイルパス、解像度、`frameSource`、`unityFrame` を返却 |
| `gaku_capture_diff` | `delay_ms=1000`, `threshold=10`, `method="auto"`, `rois?`, `save_images=false`, `output_dir?`, `name_prefix="diff"`, `require_same_source=false`, `include_motion_context=false` | 2 フレームをキャプチャして数値 `meanAbsDiff` / `maxAbsDiff` / `gtThresholdPct` とフレーム由来メタデータを返却 |
| `gaku_doctor` | `game_root?`, `ini_path?`, `log_path?` | 純標準ライブラリによる環境、`gakuloader.ini`、DLL ハッシュ、`/tools`、`gakuloader.log` チェックを実行 |
| `gaku_repro_bundle` | `output_dir?`, `name?`, `motion_key?`, `time_seconds?`, `slot_index?`, `pause=true`, `delay_ms=500`, `threshold=10`, `method="present"`, `rois?`, `capture_3d=true`, `include_face=true`, `include_burst=true`, `note?`, `settle_ms=400` | 同期した Motion/Physics/Face/Burst 診断、前後ウィンドウ PNG、任意の 3D スクリーンショット、`evidence.json`、`SUMMARY.md`、`replayCommand` を収集 |
| `gaku_log_tail` | `lines=40`, `pattern=""`, `log_path?` | 任意の正規表現／部分文字列フィルタ付きで `gakuloader.log` の末尾行を取得 |
| `gaku_tools` | `owner?` | `/tools` からすべてのネイティブおよびプラグイン登録済みツールを一覧表示 |
| `gaku_call` | `name`, `arguments?` | レジストリ名を指定して任意のレジストリツールを直接呼び出し |
| `gaku_trace` | `action` (`status\|start\|stop\|recent\|clear`), `session_name="trace"`, `output_path?`, `capture_snapshots=true`, `clear_buffer=false`, `limit=40`, `include_errors=true` | Action Trace の記録と JSONL 永続化を管理 |
| `gaku_flow_list` | `{}` | 検出可能な `*.flow.json` ワークフローを一覧表示 |
| `gaku_flow_run` | `flow`, `params?`, `capture_on_fail=true`, `dry_run=false` | モーダルガードおよび失敗時スナップショット付きで宣言的 Flow を実行またはドライラン |
| `gaku_flow_export` | `name`, `description=""`, `limit=60`, `trace_path?`, `output_flow_path?`, `export_skill=false`, `skill_root_dir?`, `include_errors=false` | 記録した Action Trace を堅牢化した `.flow.json` および任意の Antigravity Skill へエクスポート |

---

## 2. 動的プラグインツール（`gakuautotools.registry/v1`）

プラグインは `GakuAutoToolsRegistryV1::registerTool`（`include/GakuAutoToolsRegistry.h`）を呼び出してツールを登録します。`gaku_mcp_server.py` は `base.*` 以外の各ツールを自動的に `gaku_<sanitized_name>` として公開し（さらにエイリアス `screenshot.capture_3d` → `gaku_screenshot_3d` を付与）、プラグインのロード・アンロード時に `notifications/tools/list_changed` を送出します。

GakuAutoTools はプラグイン非依存のホストレジストリとして動作するため、**GakuAutoTools は外部プラグインの動的ツールに関するマニュアルや制約ドキュメントを管理しません**。各プラグインが独自に登録ツール、パラメータ仕様、実行時境界を所有・文書化します（例：`GakuMotion` は自身のリポジトリで `docs/MCP_TOOLS.md` と `docs/CONTROL_API_V1.md` を管理しています）。実行時は `gaku_tools`（または `GET /tools`）を呼び出して稼働中のツール名、説明、`inputSchema` 定義を確認してください。

`python/client.py` のデフォルト安全ルール：`allow_danger=True` が明示されない限り、`DANGER_KEYWORDS` は `ジュエル`、`購入`、`課金`、`有償`、`宝石`、`破棄`、`リタイア`、`放弃`、`重置`、`清除缓存`、`清除全部缓存`、`删除本地数据`、`データ削除` に一致する `tap_text` および `tap_node` 呼び出しをブロックします。

---

## 3. ネイティブ HTTP エンドポイント（`127.0.0.1:17170`）

空でないトークンが設定されている場合、すべてのルートでオプションヘッダー `X-Gaku-Token` が検証されます。

- `GET /health` — 軽量なオンライン／ウィンドウ／ランタイム準備状況チェック（`ticks`、`clientWidth`、`clientHeight`）
- `GET /status` — 拡張ランタイムステータス（`toolCount`、`frameProvider`、`presentCapture`）
- `GET /game/state` — Unity メインスレッド上でネイティブシーンと Live スナップショットを取得
- `GET /tools` — 登録済みツールの JSON 一覧（`owner`、`name`、`description`、`inputSchema`、`executionThread`）
- `POST /call` — ボディ `{"name": "...", "arguments": {...}}`；`AnyThread` または Unity メインスレッド（`main`）でディスパッチ
- `GET /ui/snapshot` — クエリ `filter`、`includeButtons`（`0|1`）、`timeoutMs`（`500..10000`）
- `POST /input/tap` — ボディ `{"x": int, "y": int, "holdMs": int, "activate": bool}`
- `POST /input/swipe` — ボディ `{"x1": int, "y1": int, "x2": int, "y2": int, "durationMs": int, "holdMs": int, "fps": int, "activate": bool}`
- `POST /input/guard` — ボディ `{"enabled": bool}`
- `POST /window/guard` — ボディ `{"keepBottom"?: bool, "sendToBottom"?: bool, "focus"?: bool, "ensureTaskbar"?: bool, "target"?: "game|panel|console"}`
- `POST /audio/mute` — ボディ `{"muted": bool}`
- `POST /window/fit` / `POST /window/resize` — 9:16 フィットまたは明示的な `{"width": int, "height": int}`
- `GET /frame.raw`（レガシーエイリアス `GET /frame/bgr`）— クエリ `width`、`height`；生の BGR24 バイト列とともに `X-Frame-Width`、`X-Frame-Height`、`X-Frame-Format: bgr24`、`X-Unity-Frame`、`X-Frame-Source`（`present` または `screenshotmanager` などの Provider 名）ヘッダーを返却

### ネイティブゲーム状態

`activeScene` は Unity のアクティブシーン名です。ネイティブ Live コンポーネントが存在する場合、`mode` は `live` または `panorama_live` になります。その他のシーンでは、利用可能な場合に最前面画面のランタイムクラス名が `mode` に設定されます。

`live.state` は `inactive`、`not_started`、`playing`、`paused`、`ended`、`unknown` のいずれかになります。Campus の再生状態は、Unity Director 生の `PlayState` を表す `live.directorState` と異なる場合があります。`live.timelineSeconds` と `live.durationSeconds` はマスター Director から取得され、未観測の値は `null` で表されます。複数の Live コントローラーを一意に判別できない場合、状態は `unknown`、タイムライン値は `null` になります。

`actorSource` はバインド済み Live キャストの場合は `liveBinder`、ゲーム全体のアクターレジストリの場合は `runtimeRegistry` です。`actors` には、利用可能な場合にコントローラー名、Unity インスタンス ID、アクターインデックス、キャラクター ID、アクティブフラグが含まれます。インスタンス ID は現在のアクター生存期間中のみ有効として扱ってください。既知の空リストは `[]`、取得不可リストは `null` です。

`playing` や `ended` などのネイティブ状態を待つには、`gaku_wait_for` の `live_state` を使用してください。これらの読み取り操作はカーソルを動かさず、フォアグラウンド化を要求せず、Live 再生状態も変更しません。
