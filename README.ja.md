<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/GakuAutoTools-logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/GakuAutoTools-logo-light.svg">
    <img src="assets/GakuAutoTools-logo-light.svg" width="460" alt="GakuAutoTools — MCP automation for Gakumas">
  </picture>
</p>

<p align="center"><b>AI エージェントが裏で『学園アイドルマスター』を自動操作。マウスとフォーカスは常にあなたのまま。</b></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-513BDF" alt="MIT ライセンス"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-513BDF" alt="Windows 10 / 11">
  <img src="https://img.shields.io/badge/MCP-server-513BDF" alt="MCP サーバー">
  <img src="https://img.shields.io/badge/Python-3.10%2B%20stdlib-513BDF" alt="Python 3.10+ 標準ライブラリのみ">
</p>

<p align="center"><a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <b>日本語</b></p>

GakuAutoTools は、Antigravity、Claude、Codex、Cursor などの任意の MCP クライアントから、他のウィンドウの背後に隠れた『学園アイドルマスター』（PC DMM版 / `gakumas.exe`）の UI テキスト取得、タップ操作、宣言的フロー実行、再現可能な 3D/2D エビデンス収集を可能にします。物理マウスカーソルを奪ったり、ウィンドウを強制前面化したり、`GakuLocalify` のテキストフックと競合したりすることはありません。

## GakuAutoTools の特長

- **マウスとフォアグラウンドウィンドウを奪わない**：`VirtualInput` が `GetCursorPos` / `GetKeyState` / `GetAsyncKeyState` の偽装を Unity ウィンドウスレッド内に隔離し、クライアントメッセージを直接投稿します。
- **未起動からのコールドブートからタスク完了まで一気通貫**：`gaku_launch_game` と [Gaku-Mod-Tools/Mod-Directory](https://github.com/Gaku-Mod-Tools/Mod-Directory) に収録された任意のサードパーティ DMM バイパスランチャーを組み合わせることで、起動・ログイン/お知らせポップアップ処理・フロー実行・エビデンス出力・安全な終了までを無人・ワンパスで完結できます。`keep_bottom`（Unity ウィンドウ・デバッグコンソール・F1 パネルをフォーカスを奪わず `HWND_BOTTOM` に維持）、`mute`（プロセス単位の WASAPI ミュート）、タスクバー登録の安定化にも対応しています。
- **全画面スクショの当て推量ではなく本物の Unity UI ツリーを取得**：`Il2CppUiProbe` がアクティブな `Canvas` 階層をオンデマンドで走査し（`TMP_Text` / `Text` / `Selectable`）、重複排除したコンパクトな出力を返すため、`GakuLocalify` のテキストセッターフックと競合しません。
- **Base64 肥大化ゼロのバックグラウンドフレーム取得**：`/frame.raw` は生のバイナリ BGR24 フレームを配信します（`ScreenshotManager` が読み込まれている場合はその Provider に委譲し、未読み込み時は D3D12 `Present` を遅延フック）。MCP キャプチャツールはファイルパスまたは数値ピクセル差分のみを返します。
- **組み込み F1 デスクトップ UI ステータスパネル**：`GakuLoader` の F1 パネル（Dear ImGui）内に、ベクターアイコン、バージョン、HTTP サーバー状態、各サブシステムの準備状況、リアルタイムのエージェント活動と直近リクエスト履歴、`Input Guard` トグルを備えた軽量ダッシュボードを描画します。
- **疎結合レジストリと完全ゼロ依存 Python**：`GakuAutoTools.dll` は `GakuMotion`、`ScreenshotManager`、`VideoExporter` に対するコンパイル時依存を持たず、Python 側ツール（`client.py`、`gaku_mcp_server.py`、`doctor.py`、`repro_bundle.py`、`flow_runner.py`）は Python 3.10+ 標準ライブラリのみで動作します。

## クイックスタート

`GakuAutoTools.dll` を `<ゲームディレクトリ>/GakuLoader/plugins/` に配置し（または `build.ps1` でソースからビルドし）、MCP クライアント設定に stdio MCP サーバーを登録します（設定例：[mcp_config.example.json](mcp_config.example.json)）：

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

| クライアント | 設定場所 / コマンド |
|---|---|
| Antigravity | `~/.gemini/config/mcp_config.json` |
| Claude Code | `claude mcp add gaku-autotools -- python <path-to-GakuAutoTools>/python/gaku_mcp_server.py` |
| Cursor | `~/.cursor/mcp.json` |
| Codex | `codex mcp add gaku-autotools -- python <path-to-GakuAutoTools>/python/gaku_mcp_server.py` |

MSBuild ソースビルド、`-Deploy` フラグ、環境変数、スターターワークスペース `skills/`、`hiro-gakumas-hero`（`HIRO_DEVICE=gaku`）連携については [docs/setup.ja.md](docs/setup.ja.md) を参照してください。

AI エージェントにそのまま設定を依頼することもできます：

```text
Set up GakuAutoTools (https://github.com/crested-ezios/GakuAutoTools) in my MCP settings:
clone or locate the repo, verify Python 3.10+ and run `python python/doctor.py`,
then register a stdio MCP server named "gaku-autotools" with command "python"
and args ["<repo-path>/python/gaku_mcp_server.py"]. Tell me once configured.
```

`python python/doctor.py` を実行すれば、パス、DLL ハッシュ、`gakuloader.ini`、稼働中の `/tools`、登録済みプラグイン、`gakuloader.log` をいつでも検証できます。

## クローズドループ自動化：ゲーム未起動からタスク完了まで

[Gaku-Mod-Tools/Mod-Directory](https://github.com/Gaku-Mod-Tools/Mod-Directory) に索引された任意のサードパーティランチャー（例：[`Gakumas_Launcher`](https://github.com/a4nqi3n/Gakumas_Launcher) や [`gakumas-launcher`](https://github.com/i0rph/gakumas-launcher)）と組み合わせることで、GakuAutoTools はゲーム未起動の状態から完全無人の実行ループを構築できます：

```text
[1. コールド起動] ────▶ [2. タイトル → ホーム画面] ────▶ [3. 目標フロー / 検証実行] ────▶ [4. 証跡保存と安全な終了]
gaku_launch_game         title_to_home フロー          home_to_dance_room /          repro_bundle / PNG 差分 /
(Screenmanager 異常値    (テキスト無し Start タップ、   gaku_call("motion.*") /       gaku_stop_game (WM_CLOSE
 削除 & /health ポーリング) ダウンロード確認・告知閉じ)  diag.* / hiro デバイス連携)    グレースフル終了優先)
```

ゲームが閉じている状態から、自然言語のプロンプト 1 つで完結します：

```text
ゲームを起動して3人ダンスレッスン室に入り、前後フレーム差分と3Dスクリーンショット付きの repro_bundle を収集してからゲームを終了して。
```

エージェントは `gaku_launch_game` → `gaku_flow_run("title_to_home")` → `gaku_flow_run("home_to_dance_room", {"run_repro": true})` → `gaku_stop_game` を順に実行し、DMM Game Player の操作やログインポップアップのクリック、マウスの明け渡しを一切要求しません。

> **設計上の明確な分離**：GakuAutoTools はサードパーティ製ランチャーのバイナリやアカウント認証情報を一切同梱・改変しません。`GAKU_LAUNCHER_PATH`（または `gaku_launch_game(target_path=...)`）に自身のランチャーやショートカットを指定するか、通常通り DMM 経由で起動してから接続してください。詳細は [docs/setup.ja.md](docs/setup.ja.md#オプションのコールドブートランチャーmod-directory) を参照してください。

## 他方式との比較

| | GakuAutoTools | 汎用 Computer Use | Win32 / OCR スクリプト |
|---|:-:|:-:|:-:|
| 物理マウスとフォーカスを奪わない | ✅ Unity スレッド分離仮想入力 | ❌ カーソル移動・フォーカス奪取 | ⚠️ ウィンドウ移動や遮蔽で失敗しがち |
| 他ウィンドウの背後で動作 | ✅ 直接クライアントメッセージ + DXGI `Present` | ❌ 可視フォアグラウンド必須 | ⚠️ `BitBlt` / `PrintWindow` は遮蔽時に黒画面 |
| 正確な Unity テキスト・ノードパス取得 | ✅ `Il2CppUiProbe`（コンパクトモード） | ❌ 毎回全画面スクショ | ⚠️ OCR によるラベル誤認識 |
| `GakuMotion` / `Screenshot` / `Video` 連携 | ✅ 動的 `gakuautotools.registry/v1` | ❌ UI クリックのみ | ❌ UI クリックのみ |

## 使い方

```console
$ python python/doctor.py --json
$ python python/flow_runner.py list
$ python python/flow_runner.py run title_to_home
$ python python/flow_runner.py run home_to_dance_room --param run_repro=true
$ python python/repro_bundle.py --name btw_t69 --motion "Beyond the way" --time 69.25 --slot 0
```

| ツール / CLI | 機能 |
|---|---|
| `gaku_ui_snapshot` / `probe_m0.py ui` | クライアント座標と任意の Unity 階層パスを含む重複排除済みのコンパクトなテキスト／ボタン UI ツリーを取得 |
| `gaku_tap_text` / `gaku_wait_for` | セマンティックタップ（完全一致・一意性検証・オフセット・タップ後検証）およびイベント駆動待機（`scene`、`topScreen`、`motion_ready`） |
| `gaku_capture_window` / `gaku_capture_diff` | ウィンドウ全体の PNG 出力と、`frameSource`・`unityFrame` メタデータ付きの画像レス数値ピクセル差分比較 |
| `gaku_trace` / `gaku_flow_run` / `gaku_flow_export` | 操作トレースの記録、スナップショットによる生 `tap(x,y)` の逆引き解決、堅牢化した `.flow.json` / `SKILL.md` のエクスポート |
| `doctor.py` / `repro_bundle.py` | スタンドアロン環境診断、および共有可能な Motion 再現エビデンスバンドル（`evidence.json`、`SUMMARY.md`、フレーム、診断情報） |
| `gaku_tools` / `gaku_call` / `gaku_<plugin>_*` | `GakuMotion`、`ScreenshotManager`、`VideoExporter` から動的マッピングされるツール（`notifications/tools/list_changed` 対応） |

MCP スキーマ、HTTP エンドポイント、Flow DSL 構文の詳細は [docs/tools.ja.md](docs/tools.ja.md) および [docs/flows.ja.md](docs/flows.ja.md) を参照してください。

## 安全性とユーザー主導の制御

- **ローカルホスト限定 + オプションのトークン認証**：HTTP サーバーは常に `127.0.0.1`（デフォルトポート `17170`）のみにバインドされ、`X-Gaku-Token` 認証をサポートします。
- **破壊的操作ガード**：`tap_text` と `flow_runner` は `allow_danger=True` が明示的に渡されない限り、不可逆な操作ラベル（`ジュエル`、`購入`、`課金`、`リタイア`、`放弃`、`清除全部缓存`、`删除本地数据`、`データ削除` など）をブロックします。
- **タイムアウト安全なメインスレッドキュー**：`MainThread.hpp` はアトミック CAS キャンセルと `std::shared_ptr` コンテキストを採用しており、タイムアウトしたリクエストが後からダングリング参照や古い処理を実行することはありません。
- **グレースフル終了 + 画面レジストリ浄化**：`stop_game` は `/F` 強制終了の前に `WM_CLOSE` / `QuitGuard` による安全な終了を試行し、`launch_game` は起動前に破損した Unity `Screenmanager` 横画面レジストリ寸法を自動削除します。
- **プレイヤー向け配布パックからの分離**：一般ユーザー向けの All-in-One バンドルには `GakuAutoTools.dll` を含めず、クリエイターおよびテスターが個別に導入する設計としています。

## プラグイン機能と境界

| 読み込まれたプラグイン | 入力 & UI プローブ | バックグラウンド取得 (`/frame.raw`) | 動的プラグインツール (`gakuautotools.registry/v1`) |
|---|:-:|:-:|:-:|
| `GakuAutoTools` のみ | ✅ | ✅ 遅延 D3D12 `Present` | 基本の `base.*` ツールのみ |
| + `ScreenshotManager` | ✅ | ✅ `GakuAutoToolsFrameProviderV1` | ✅ オフスクリーン撮影・機能照会ツール（例：`screenshot.*`） |
| + `GakuMotion` | ✅ | ✅ | ✅ モーション、ステージ、フォーメーション、カメラ、診断ツール（例：`motion.*`、`diag.*`） |
| + `VideoExporter` | ✅ | ✅ | ✅ 動画録画・書き出しツール（例：`video.*`） |

設計上、GakuAutoTools は外部プラグインから疎結合に保たれています。各プラグインは `gakuautotools.registry/v1` 経由で独自のツールと JSON Schema を登録し、それぞれのリポジトリで MCP ツールマニュアルと実行時制約（例：`GakuMotion/docs/MCP_TOOLS.md`）を管理します。稼働中のツールはいつでも `gaku_tools`（または `GET /tools`）で確認できます。

## トラブルシューティング

まず `python python/doctor.py` を実行してください。UI を一切クリックせずに、パス、`GakuAutoTools.dll` の SHA-256、`gakuloader.ini`、HTTP `/tools`、`gakuloader.log` を検査します。

- **`127.0.0.1:17170` に接続できない**：`gakumas.exe` が `GakuLoader`（`version.dll`）経由で起動していること、および `gakuloader.ini` で `GakuAutoTools.dll = true` になっていることを確認してください。
- **Unity メインスレッド待機中の HTTP `503`**：重いアセットやシーンのロード中に一時的に発生することがあります。`wait_for` と `ui_snapshot` は安全にリトライし、タイムアウトしたネイティブタスクはアトミックにキャンセルされます。
- **`hiro-gakumas-hero`（`HIRO_DEVICE=gaku`）の実行時**：日本語の原文 UI を維持するため、`gakuloader.ini` で `GakuLocalify.dll` を無効化（または `probe_m0.py profile hiro` を実行）してください。

詳細は [docs/setup.ja.md](docs/setup.ja.md#6-検証とトラブルシューティング) を参照してください。

## ライセンス

[MIT License](LICENSE)。サードパーティ製インターフェースに関する表記は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) に記載されています。
