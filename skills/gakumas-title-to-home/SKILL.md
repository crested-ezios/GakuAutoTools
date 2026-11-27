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
   Optional overrides: `--param login_timeout_s=90` or `--dry-run`.

## Embedded Guardrails & Notes
- **No-text Title Start**: `TAP TO START` is a sprite image rather than `TMP_Text`, so the flow uses viewport ratio `tap_ratio(0.5, 0.65)` (avoiding `数据关联` top-left and `菜单` bottom-right).
- **Asset Download Popup (`数据下载` / `データダウンロード`)**: Handled automatically via `on_modals` clicking `SheetRoot/Buttons/ExecuteButton`.
- **Login Bonus & Multi-layer Promo Banners**: `DailyLoginBonusScreenPresenter` and consecutive Home banners (both text-button banners like `"前往扭蛋"` and textless outfit banners) are dismissed safely via bottom-center `tap_ratio(0.5, 0.952)` below `"主页"`.
- Canonical flow source: `flows/title_to_home.flow.json`.
