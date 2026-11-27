---
name: gakumas-dance-room-repro
description: Navigate 学园偶像大师 from Home into the 3-person Dance Practice Room (Photography), auto-fill idol slots if empty, wait for Motion/Actor ready, and optionally collect a repro_bundle.
---

# Gakumas 3-Person Dance Room Entry & Repro

## When to Use
Use this skill whenever an agent needs to enter the 3-person Dance Practice Room (`env_3d_adv_danceroom-*`) from Home (for Motion testing, `diag_physics` / `diag_face`, 3D screenshot checks, or `repro_bundle` evidence capture).

## Preferred Invocation
1. **MCP tool** (preferred):
   - Navigation only: `gaku_flow_run(flow="home_to_dance_room")`
   - Navigation + synchronized evidence bundle: `gaku_flow_run(flow="home_to_dance_room", params={"run_repro": true, "repro_name": "dance_check"})`
2. **CLI script** (pure Python stdlib):
   ```powershell
   python skills/gakumas-dance-room-repro/scripts/run_dance_room.py
   python skills/gakumas-dance-room-repro/scripts/run_dance_room.py --repro --name dance_check
   ```

## Embedded Guardrails & Known Constraints
- **Promo Banner Blocking Home Menu**: If a promo banner blocks the bottom-right Menu icon (`rx=0.898, ry=0.953`), `on_modals` dismisses the banner (`rx=0.5, ry=0.952`) and retries opening Menu before tapping `"拍摄"` / `"撮影"` with `offset_y=-35`.
- **Duplicate Stage Label**: On `PhotographyPrepareStageSelectScreenPresenter`, once selected, `"舞蹈训练室"` appears in both `HeaderRoot/StageTitle` and `PhotographyPrepareStageSelectListCell`. The flow targets `PhotographyPrepareStageSelectListCell` via `tap_node` to avoid hitting the header.
- **Empty Idol Slots**: Tries `"开始拍摄"` first to preserve manually chosen idols; if the button is disabled (stays in `Photography`), taps `"随机设置"`, confirms `"拍摄设置确认"`, then starts shooting.
- **3-Idol Formation Track Switch Boundary**: Once inside the 3-person Dance Room (`formationActive == true`), `motion.load` / `offset` return `Unsupported` by design (`GkControlCore.inl`); playback (`play`/`pause`/`seek`/`speed`), diagnostics (`diag.*`), `screenshot_3d`, and `repro_bundle` work normally.
- Canonical flow source: `flows/home_to_dance_room.flow.json`.
