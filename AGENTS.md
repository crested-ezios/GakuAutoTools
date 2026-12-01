# GakuAutoTools

## 仓库与分支模型

- `git-work/GakuAutoTools` 为单分支（`main`）仓库。
- **检查点提交边界**：`feat/<name>` 与 `fix/<name>` 分支完成一轮修改后自动本地提交作为检查点，保持工作区干净；涉及实机运行的主干（`main`）集成改动若仅通过离线测试而尚未经过实机验收，则保留在工作区，待实机验收通过（或经授权的纯文档/契约治理）后再本地提交；未经明确授权，不要推送（push）到远程仓库。

## 构建与验证

- **原生 DLL 与测试**：使用 `build.ps1`（`-Target Runtime|Tests|All`）执行本地 MSVC/MSBuild 构建（`GakuAutoTools.vcxproj`）及原生验证（`tests/run_tests.ps1`，用于检查 `GakuPlugin_Query` / `GakuPlugin_QueryMetadata` 导出符号，并编译运行 `test_gaku_autotools.cpp`）。
- **Python 单元测试**：运行 `python -m unittest discover -s python -p "test_*.py" -v`（纯 Python 3.10+ 标准库）。
- **契约头文件一致性**：运行 `powershell -NoProfile -ExecutionPolicy Bypass -File tools\check_contract_headers.ps1`，校验 `include/` 下随仓引入的头文件与同级 `GakuLoader-API`/`GakuLoader`、`GakuMotion` 及 `ScreenshotManager` 仓库检出副本的 SHA256 一致性。
- **流程编排器（Flow runner）**：使用 `python python/flow_runner.py`（`list`、`run <flow>`）执行 `flows/` 目录下的声明式 `.flow.json` 工作流。

## 架构、安全与技能

- **本地回环 HTTP**：进程内服务端（`src/HttpServer.hpp`、`python/client.py`）严格仅绑定至 `127.0.0.1:17170`，并支持可选的 `X-Gaku-Token` 鉴权。
- **MCP 服务器**：`python/gaku_mcp_server.py` 是零依赖 stdio MCP 服务器，暴露内置 UI/抓帧/流程工具以及动态 `gakuautotools.registry/v1` 插件工具。
- **危险关键词防护**：`DANGER_KEYWORDS` 与 `DANGER_PATTERNS`（`python/client.py` 中的 `match_danger_label`）会在 `tap_text` 与 `flow_runner.py` 中拦截破坏性或不可逆操作（如消费/购买、清除缓存、重置账号、放弃/退场），除非显式覆盖放行。
- **工作区技能同步**：每当技能说明或辅助脚本变更时，保持 `skills/`（`gakumas-title-to-home`、`gakumas-dance-room-repro`）与工作区 `.agents/skills/` 同步。

## 规范与边界

- 所有 `.ps1` 脚本必须严格保持纯 ASCII 编码（兼容 Windows PowerShell 5.1 的 ANSI 解析）。
- 本地工作交接与规划记录存放在 `DevAgents/handoffs/`（已通过 `DevAgents/` 在 `.gitignore` 中忽略）；`docs/` 仅保留长期持久化文档（不设 `docs/history/`）。
- **实机部署与验收边界**：
  - `GakuAutoTools` 本身即提供实机自动化验收所需的 MCP / HTTP 运行时基础设施；操作时仍须严格遵守 `DANGER_KEYWORDS` 防护约束。
  - 当具备自动化实机验收条件（如已知游戏目录 `F:\Games\gakumas` 与 `GakuAutoTools` 自动化工具）时，执行自动部署（`-Deploy`）或实机控制前，须先将游戏目录中将被覆盖的现有文件（包括 `GakuAutoTools.dll`）备份至 `backup/{timestamp}/`（勿提交入 Git），再部署至游戏目录自行执行实机验收。
  - 若为不稳定的新功能探索，默认需在验收完毕后从 `backup/{timestamp}/` 还原游戏环境；若为针对已知问题的修复，实机验收通过后可默认留在游戏目录。
  - 不具备自动化实机验收条件时，仍不得擅自部署、拉起或控制实机游戏。
- **对外 PR 边界**：向上游或外部仓库提交 PR 时，默认不要把 `AGENTS.md`、`DevAgents/` 等本地代理治理文档一并带入。
