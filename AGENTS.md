# GakuAutoTools

## 仓库与分支模型

- `git-work/GakuAutoTools` 为单分支（`main`）仓库。
- 经过验证的本地检查点请直接提交至 `main`；未经明确授权，不要推送（push）到远程仓库。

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
- 除非当前任务明确授权，否则禁止自动部署（`-Deploy`）、拉起或控制实机游戏，或向远程仓库推送。
