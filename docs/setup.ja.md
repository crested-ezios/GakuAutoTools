# セットアップ・ビルド・デプロイ

[← README に戻る](../README.ja.md) | [English](setup.md) | [简体中文](setup.zh-CN.md) | **日本語**

## 1. 動作要件

- **OS**：Windows 10 または Windows 11 (x64)
- **ゲームホスト**：`GakuLoader`（`version.dll`、ABI v1）を導入した `gakumas.exe`
- **Python**：Python 3.10+（標準ライブラリのみで動作；`numpy`、`Pillow`、`cv2` は任意の高速化オプション）
- **ビルドツールチェーン** *（`GakuAutoTools.dll` をソースからビルドする場合のみ必要）*：Visual Studio 2022+（`v143` または `v145` MSVC x64 ツールセット）+ Windows 10/11 SDK

---

## 2. ネイティブ DLL のビルドとデプロイ

```powershell
# Release x64 DLL のコンパイル + 契約整合性チェック + C++ ホストテストの実行
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Target All

# コンパイル済み GakuAutoTools.dll をゲームの GakuLoader\plugins フォルダへ配置
# （GAKU_LOADER_PLUGINS / GAKU_GAME_ROOT / 標準パスを自動検出し、-DeployDir で明示指定も可能）
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Target Runtime -Deploy
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Target Runtime -Deploy -DeployDir "<path-to-game>\GakuLoader\plugins"
```

兄弟リポジトリ（`GakuLoader`、`GakuMotion`、`ScreenshotManager`）が存在しない環境で `-Target All` または `-Target Tests` を単独実行した場合、`tools/check_contract_headers.ps1` は存在しないディレクトリを安全にスキップしつつ DLL エクスポート（`GakuPlugin_Query`、`GakuPlugin_QueryMetadata`）を検証します。

---

## 3. ネイティブプラグイン設定

任意のネイティブ設定ファイル：`<game>\GakuLoader\Configs\gaku.autotools\config.json`

```json
{
  "port": 17170,
  "token": "",
  "enableVirtualInput": true,
  "enableUiProbe": true,
  "keepBottomOnStartup": false,
  "muteOnStartup": false
}
```

- HTTP サーバーは常にループバックアドレス（`127.0.0.1`）へのバインドを強制します。
- 環境変数 `GAKU_AUTOTOOLS_PORT` と `GAKU_AUTOTOOLS_TOKEN` は `config.json` の値を上書きします。

---

## 4. Python および MCP クライアント環境変数

| 変数名 | 用途 |
|---|---|
| `GAKU_AUTOTOOLS_URL` | 完全なベース URL を上書き（デフォルト `http://127.0.0.1:17170`） |
| `GAKU_AUTOTOOLS_PORT` | DLL と Python クライアントの両方が使用するポートを上書き |
| `GAKU_AUTOTOOLS_TOKEN` | 任意の `X-Gaku-Token` 認証ヘッダー |
| `GAKU_AUTOTOOLS_KEEP_BOTTOM` | `1`/`true` で起動時に Unity、デバッグコンソール、F1 パネルをフォーカスを奪わず `HWND_BOTTOM` に維持 |
| `GAKU_AUTOTOOLS_MUTE` | `1`/`true` で起動時に `gakumas.exe` と子プロセスの WASAPI オーディオセッションをミュート |
| `GAKU_GAME_ROOT` | `gakumas.exe` / `GakuLoader` を含むゲームフォルダを明示指定 |
| `GAKU_LOADER_ROOT` | `GakuLoader` フォルダを明示指定 |
| `GAKU_LOADER_PLUGINS` | `-Deploy` 用の `GakuLoader/plugins` フォルダを明示指定 |
| `GAKU_LOADER_INI` | `gakuloader.ini` のパスを明示指定 |
| `GAKU_LOADER_LOG` | `gakuloader.log` のパスを明示指定 |
| `GAKU_LAUNCHER_PATH` | ゲームランチャーのショートカット（`.lnk`）または `gakumas.exe` のパスを明示指定 |
| `GAKU_AUTOTOOLS_CAPTURES` | デフォルトのキャプチャ保存先ディレクトリ（`./captures`）を上書き |
| `GAKU_FLOWS_DIR` | `*.flow.json` ファイルをスキャンする追加ディレクトリ |
| `GAKU_AGENTS_DIR` | フローおよびスキル探索に使用するワークスペース `.agents` ディレクトリ |
| `GAKU_AUTOTOOLS_PYTHON` | スタンドアロン Skill ラッパー用に `GakuAutoTools/python` のパスを上書き |

### MCP クライアント設定例

[mcp_config.example.json](../mcp_config.example.json) を参照してください。Antigravity（`~/.gemini/config/mcp_config.json`）または Cursor（`~/.cursor/mcp.json`）向けの設定例：

```json
{
  "mcpServers": {
    "gaku-autotools": {
      "command": "python",
      "args": ["<path-to-GakuAutoTools>/python/gaku_mcp_server.py"],
      "env": {
        "GAKU_AUTOTOOLS_PORT": "17170",
        "GAKU_GAME_ROOT": "<optional-path-to-gakumas>"
      }
    }
  }
}
```

### スターター Agent Skills の導入（Antigravity）

[`skills/`](../skills/)（`gakumas-title-to-home` および `gakumas-dance-room-repro`）をワークスペースの `.agents/skills/` ディレクトリへコピーすると、Antigravity が自動的に検出します。

### オプションのコールドブートランチャー（Mod-Directory）

エージェントがオフライン状態（`game_not_running`）からゲームを自動起動し、ログイン・ポップアップ処理を経てタスク完了まで進められるようにするには：

1. [Gaku-Mod-Tools/Mod-Directory](https://github.com/Gaku-Mod-Tools/Mod-Directory) に掲載されている任意のサードパーティ製 DMM バイパスランチャー（例：[`Gakumas_Launcher`](https://github.com/a4nqi3n/Gakumas_Launcher) や [`gakumas-launcher`](https://github.com/i0rph/gakumas-launcher)）を各自で導入します。GakuAutoTools はランチャーのバイナリや認証情報を一切同梱・管理しません。
2. MCP の `env` に `GAKU_LAUNCHER_PATH` を設定します（または `GAKU_GAME_ROOT` 内に `gakumas (bypass DMM).lnk` ショートカットを配置するか、`gaku_launch_game` に `target_path` を直接渡します）。
3. `gaku_launch_game` 実行時、GakuAutoTools は必要に応じて `gakuloader.ini` プロファイル（`debug` / `hiro`）を切り替え、起動前に破損した Unity `Screenmanager` 横画面レジストリ寸法を削除し、デタッチ状態で起動して `/health` がオンラインになるまでポーリングします。そのまま `gaku_flow_run(flow="title_to_home")` や後続ワークフローへ接続でき、完了後は `gaku_stop_game` で終了できます。

---

## 5. `hiro-gakumas-hero` 連携

```powershell
$env:HIRO_DEVICE = "gaku"
$env:HIRO_RUNTIME = "own"
# hiro 実行時に日本語オリジナル UI を維持する：
python python\probe_m0.py profile hiro
```

後でローカルデバッグ用に `GakuLocalify.dll` を再度有効化するには：

```powershell
python python\probe_m0.py profile debug
```

---

## 6. 検証とトラブルシューティング

```powershell
# オフライン＆オンライン環境チェック（UI を一切クリックしません）
python python\doctor.py
python python\doctor.py --json

# ゼロ依存 Python テストスイート全体の実行
python -m unittest discover -s python -p "test_*.py" -v
```

よくある問題：
- **`game_not_running` / `127.0.0.1:17170` への接続拒否**：`version.dll`（`GakuLoader`）、`GakuAutoTools.dll` の存在、および `gakuloader.ini` の `[plugins]` 内で `GakuAutoTools.dll = true` になっていることを確認してください。
- **`/ui/snapshot` または `/call` での HTTP `503`**：シーンロード中に Unity メインスレッドがビジー状態です。`wait_for` と `ui_snapshot` は自動的にリトライし、タイムアウトしたネイティブメインスレッドタスクは `MainThreadTaskPhase` によってアトミックにキャンセルされます。
- **クラッシュ後の Unity ウィンドウ向き・サイズの破損**：`GakuAutoToolsClient.launch_game` は起動前に異常な Unity `Screenmanager Resolution Width/Height`（`width > height`）レジストリキーを自動的に削除します。
