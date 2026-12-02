---
name: gakumas-title-to-home
description: Navigate 学园偶像大师 from Title screen to clean Home (handling data download confirm, LoginBonus, and Home promo banners) using GakuAutoTools Flow Runner.
---

# Gakumas Title to Home

## When to Use
Use this skill when launching `gakumas.exe` or returning from the Title screen so the game reaches a clean, modal-free `HomeTopScreenPresenter` before starting other UI flows.

## Preferred Invocation
1. **MCP tool** (single call, no multi-turn UI guessing):
   - `gaku_flow_run(flow="title_to_home")`
2. **CLI script** (pure Python stdlib):
   ```powershell
   python skills/gakumas-title-to-home/scripts/run_title_to_home.py
   ```
   Optional overrides: `--param login_timeout_s=150` or `--dry-run`.

## Embedded Guardrails & Notes
- **Title Start & Blink-Aware Retry**: `TapStartBase/TapLabel` (`"TAP TO START "` at `ry ≈ 0.807`) blinks via `CanvasGroup.alpha`, which can drop it intermittently from `ui_snapshot`. The flow waits briefly for `TAP TO START`, taps `(0.5, 0.807)` with `activate=true` (so background `keep_bottom` windows still process the tap), and automatically retries if Title remains idle.
- **Network Timeout / Retry Dialog (`通信错误` / `FBR_ERR_TIMEOUT`)**: Handled mid-wait via `on_modals` matching `通信错误` / `通信エラー` / `是否重试` / `TIME_OUT` / `FBR_ERR_TIMEOUT` and tapping `"是"` / `"はい"` / `"リトライ"` (`activate=true`).
- **Asset Download Popup (`数据下载` / `データダウンロード`)**: Handled automatically via `on_modals` clicking `SheetRoot/Buttons/ExecuteButton`.
- **Login Bonus & Multi-layer Promo Banners**: `DailyLoginBonusScreenPresenter` and consecutive Home banners (both text-button banners like `"前往扭蛋"` and textless outfit banners) are dismissed safely via bottom-center `tap_ratio(0.5, 0.952)` below `"主页"`.
- Canonical flow source: `flows/title_to_home.flow.json`.
