// SPDX-License-Identifier: MIT
#pragma once

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

#include "../include/GakuPlugin.h"
#include "../include/GakuLanguage.h"
#include "../deps/imgui/imgui.h"
#include "AgentTelemetry.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <string>

namespace GakuAutoTools
{
    inline constexpr const char* kPluginVersion = "0.1.0";

    struct DesktopUiPanelModel
    {
        const char* version{kPluginVersion};
        uint32_t language{GAKU_LANGUAGE_ENGLISH};
        bool httpOnline{false};
        uint16_t port{17170};
        bool tokenAuthEnabled{false};
        bool runtimeReady{false};
        bool windowFound{false};
        int clientWidth{0};
        int clientHeight{0};
        bool virtualInputHooks{false};
        bool inputGuard{false};
        bool windowGuardHooks{false};
        bool keepBottom{false};
        bool audioMuted{false};
        uint64_t taskbarEnsureCount{0};
        uint64_t blockedFocusSteals{0};
        bool frameProviderRegistered{false};
        std::string frameProviderOwner;
        bool presentHookInstalled{false};
        uint32_t registeredTools{0};
        AgentTelemetrySnapshot telemetry;
    };

    struct DesktopUiPanelActions
    {
        bool toggleInputGuard{false};
        bool toggleKeepBottom{false};
        bool toggleMute{false};
    };

    struct DesktopUiStrings
    {
        const char* subtitle;
        const char* httpServerLabel;
        const char* online;
        const char* offline;
        const char* authLabel;
        const char* authToken;
        const char* authOpenLoopback;
        const char* agentStateLabel;
        const char* activePrefix;
        const char* idlePrefix;
        const char* waitingForAgent;
        const char* requestRunningSuffix;
        const char* secAgoSuffix;
        const char* minAgoSuffix;
        const char* totalLabel;
        const char* errorsLabel;
        const char* lastRequestLabel;
        const char* noneLabel;
        const char* windowLabel;
        const char* windowFound;
        const char* windowPending;
        const char* uiProbeLabel;
        const char* ready;
        const char* waiting;
        const char* hooksLabel;
        const char* active;
        const char* disabled;
        const char* toolsLabel;
        const char* frameSourceLabel;
        const char* frameDelegated;
        const char* frameLazyPresent;
        const char* hookInstalled;
        const char* standby;
        const char* windowGuardLabel;
        const char* keepBottomState;
        const char* normalState;
        const char* partialState;
        const char* taskbarFixesLabel;
        const char* blockedStealsLabel;
        const char* audioLabel;
        const char* mutedState;
        const char* audibleState;
        const char* chkInputGuard;
        const char* chkKeepBottom;
        const char* chkMuteAudio;
        const char* recentTitle;
        const char* colTime;
        const char* colEndpoint;
        const char* colStatus;
        const char* colLatency;
    };

    inline const DesktopUiStrings& GetDesktopUiStrings(uint32_t language)
    {
        static constexpr std::array<DesktopUiStrings, 4> kTable{{
            // 0 = English (GAKU_LANGUAGE_ENGLISH)
            {
                "In-process virtual input, UI probe & HTTP/MCP bridge",
                "HTTP Server:",
                "ONLINE",
                "OFFLINE",
                "Auth",
                "X-Gaku-Token",
                "Open loopback",
                "Agent State:",
                "ACTIVE",
                "IDLE",
                "Waiting for agent",
                "request running",
                "s ago",
                "m ago",
                "Total",
                "Errors",
                "Last Request:",
                "(none)",
                "Window",
                "Found",
                "Pending",
                "UI Probe",
                "Ready",
                "Waiting",
                "Hooks",
                "Active",
                "Disabled",
                "Tools",
                "Frame Source",
                "Delegated",
                "Lazy D3D12 Present",
                "Hook Installed",
                "Standby",
                "Window Guard",
                "Keep Bottom",
                "Normal",
                "Partial",
                "Taskbar fixes",
                "Blocked steals",
                "Audio",
                "Muted",
                "Audible",
                "Input Guard (suppress physical mouse LMB on Unity thread)###InputGuard",
                "Keep Bottom (No-Focus Z-Order for Game/Console/Panel)###KeepBottom",
                "Mute Audio (WASAPI)###MuteAudio",
                "Recent Agent Requests",
                "Time",
                "Endpoint / Tool",
                "Status",
                "Latency",
            },
            // 1 = Simplified Chinese (GAKU_LANGUAGE_SIMPLIFIED_CHINESE)
            {
                "进程内虚拟输入、UI 探测与 HTTP/MCP 自动化桥接",
                "HTTP 服务:",
                "在线",
                "离线",
                "认证",
                "X-Gaku-Token",
                "本地回环免密",
                "Agent 状态:",
                "活动中",
                "空闲",
                "等待 Agent 连接",
                "个请求执行中",
                "秒前",
                "分钟前",
                "总计",
                "错误",
                "最近请求:",
                "(无)",
                "窗口",
                "已找到",
                "等待中",
                "UI 探测",
                "就绪",
                "等待中",
                "Hooks",
                "已启用",
                "已禁用",
                "工具",
                "帧源",
                "已委托",
                "按需 D3D12 Present",
                "已安装 Hook",
                "待命",
                "窗口守护",
                "置底保持",
                "正常",
                "部分启用",
                "任务栏修复",
                "拦截抢焦",
                "音频",
                "已静音",
                "正常发声",
                "输入保护（在 Unity 线程屏蔽物理鼠标左键）###InputGuard",
                "保持置底（游戏/控制台/面板无焦点 Z 序）###KeepBottom",
                "静音音频（WASAPI）###MuteAudio",
                "最近 Agent 请求",
                "时间",
                "端点 / 工具",
                "状态",
                "耗时",
            },
            // 2 = Traditional Chinese (GAKU_LANGUAGE_TRADITIONAL_CHINESE)
            {
                "行程內虛擬輸入、UI 探測與 HTTP/MCP 自動化橋接",
                "HTTP 服務:",
                "線上",
                "離線",
                "驗證",
                "X-Gaku-Token",
                "本機迴路免密",
                "Agent 狀態:",
                "活動中",
                "閒置",
                "等待 Agent 連線",
                "個請求執行中",
                "秒前",
                "分鐘前",
                "總計",
                "錯誤",
                "最近請求:",
                "(無)",
                "視窗",
                "已找到",
                "等待中",
                "UI 探測",
                "就緒",
                "等待中",
                "Hooks",
                "已啟用",
                "已停用",
                "工具",
                "幀源",
                "已委託",
                "按需 D3D12 Present",
                "已安裝 Hook",
                "待命",
                "視窗守護",
                "置底保持",
                "正常",
                "部分啟用",
                "工作列修復",
                "攔截搶焦",
                "音訊",
                "已靜音",
                "正常發聲",
                "輸入保護（在 Unity 執行緒屏蔽實體滑鼠左鍵）###InputGuard",
                "保持置底（遊戲/主控台/面板無焦點 Z 序）###KeepBottom",
                "靜音音訊（WASAPI）###MuteAudio",
                "最近 Agent 請求",
                "時間",
                "端點 / 工具",
                "狀態",
                "耗時",
            },
            // 3 = Japanese (GAKU_LANGUAGE_JAPANESE)
            {
                "プロセス内仮想入力・UI プローブ・HTTP/MCP ブリッジ",
                "HTTP サーバー:",
                "オンライン",
                "オフライン",
                "認証",
                "X-Gaku-Token",
                "ローカルループバック開放",
                "Agent 状態:",
                "稼働中",
                "待機中",
                "Agent 接続待機",
                "件のリクエスト実行中",
                "秒前",
                "分前",
                "合計",
                "エラー",
                "最新リクエスト:",
                "(なし)",
                "ウィンドウ",
                "検出済み",
                "待機中",
                "UI プローブ",
                "準備完了",
                "待機中",
                "フック",
                "有効",
                "無効",
                "ツール",
                "フレームソース",
                "委譲済み",
                "遅延 D3D12 Present",
                "フック導入済み",
                "待機",
                "ウィンドウガード",
                "最背面維持",
                "通常",
                "一部有効",
                "タスクバー修復",
                "フォーカス奪取阻止",
                "音声",
                "ミュート",
                "音声あり",
                "入力ガード（Unity スレッドで物理マウス左クリックを抑止）###InputGuard",
                "最背面維持（ゲーム/コンソール/パネルの非フォーカス Z 順）###KeepBottom",
                "音声ミュート（WASAPI）###MuteAudio",
                "最近の Agent リクエスト",
                "時刻",
                "エンドポイント / ツール",
                "ステータス",
                "レイテンシ",
            },
        }};
        const uint32_t idx = (language < kTable.size()) ? language : GAKU_LANGUAGE_ENGLISH;
        return kTable[idx];
    }

    /**
     * Render the GakuAutoTools SVG icon geometry directly on an ImDrawList (viewBox 0 0 128 128).
     */
    inline void DrawAutoToolsIcon(ImDrawList* dl, ImVec2 origin, float size, ImU32 color)
    {
        if (!dl || size <= 4.0f) return;
        const float s = size / 128.0f;
        const float stroke = (std::max)(1.4f, 8.0f * s);
        auto pt = [origin, s](float x, float y) -> ImVec2 {
            return ImVec2(origin.x + x * s, origin.y + y * s);
        };

        // Square frame: M12 12 H116 V116 H12 Z
        dl->AddRect(pt(12.0f, 12.0f), pt(116.0f, 116.0f), color, 0.0f, 0, stroke);

        // Geometric 'G': M66 34 H48 L32 50 V78 L48 94 H80 L96 78 V64 H65
        const ImVec2 gPts[9] = {
            pt(66.0f, 34.0f),
            pt(48.0f, 34.0f),
            pt(32.0f, 50.0f),
            pt(32.0f, 78.0f),
            pt(48.0f, 94.0f),
            pt(80.0f, 94.0f),
            pt(96.0f, 78.0f),
            pt(96.0f, 64.0f),
            pt(65.0f, 64.0f),
        };
        dl->AddPolyline(gPts, 9, color, ImDrawFlags_None, stroke);

        // Center dot: cx=65, cy=64, r=7
        dl->AddCircleFilled(pt(65.0f, 64.0f), (std::max)(1.5f, 7.0f * s), color, 20);

        // 4-point sparkle centered at (91, 40):
        // M91 23 Q94 37 107 40 Q94 43 91 57 Q88 43 75 40 Q88 37 91 23 Z
        const ImVec2 c = pt(91.0f, 40.0f);
        auto quadPt = [&pt](ImVec2 p0, ImVec2 ctrl, ImVec2 p2, float t) -> ImVec2 {
            const float u = 1.0f - t;
            return ImVec2(
                u * u * p0.x + 2.0f * u * t * ctrl.x + t * t * p2.x,
                u * u * p0.y + 2.0f * u * t * ctrl.y + t * t * p2.y);
        };
        const ImVec2 arcs[4][3] = {
            {pt(91.0f, 23.0f), pt(94.0f, 37.0f), pt(107.0f, 40.0f)},
            {pt(107.0f, 40.0f), pt(94.0f, 43.0f), pt(91.0f, 57.0f)},
            {pt(91.0f, 57.0f), pt(88.0f, 43.0f), pt(75.0f, 40.0f)},
            {pt(75.0f, 40.0f), pt(88.0f, 37.0f), pt(91.0f, 23.0f)},
        };
        constexpr int kSteps = 5;
        for (int q = 0; q < 4; ++q)
        {
            ImVec2 prev = arcs[q][0];
            for (int step = 1; step <= kSteps; ++step)
            {
                const float t = static_cast<float>(step) / static_cast<float>(kSteps);
                const ImVec2 cur = quadPt(arcs[q][0], arcs[q][1], arcs[q][2], t);
                dl->AddTriangleFilled(c, prev, cur, color);
                prev = cur;
            }
        }
    }

    inline std::string FormatRequestLabel(const AgentRequestEntry& e)
    {
        if (!e.toolName.empty())
            return e.method + " " + e.path + " (" + e.toolName + ")";
        return e.method + " " + e.path;
    }

    inline std::string FormatActivitySummary(const AgentTelemetrySnapshot& t, uint64_t nowTickMs,
                                             const DesktopUiStrings& s)
    {
        if (t.inFlight > 0)
            return std::string(s.activePrefix) + " (" + std::to_string(t.inFlight) + " " + s.requestRunningSuffix + ")";
        if (!t.hasLastRequest)
            return std::string(s.idlePrefix) + " (" + s.waitingForAgent + ")";
        const uint64_t ageMs = (nowTickMs >= t.lastRequestTickMs) ? (nowTickMs - t.lastRequestTickMs) : 0;
        const uint64_t ageSec = ageMs / 1000ULL;
        if (ageSec < 10ULL)
            return std::string(s.activePrefix) + " (" + std::to_string(ageSec) + s.secAgoSuffix + ")";
        if (ageSec < 60ULL)
            return std::string(s.idlePrefix) + " (" + std::to_string(ageSec) + s.secAgoSuffix + ")";
        const uint64_t ageMin = ageSec / 60ULL;
        return std::string(s.idlePrefix) + " (" + std::to_string(ageMin) + s.minAgoSuffix + ")";
    }

    inline std::string FormatActivitySummary(const AgentTelemetrySnapshot& t, uint64_t nowTickMs)
    {
        return FormatActivitySummary(t, nowTickMs, GetDesktopUiStrings(GAKU_LANGUAGE_ENGLISH));
    }

    /**
     * Render the GakuAutoTools status dashboard inside GakuLoader's F1 Desktop UI panel.
     * Reports requested user actions via outActions.
     */
    inline void RenderDesktopUiPanel(const GakuDesktopUiService& desktopUi,
                                     const GakuAppearanceService* appearance,
                                     const DesktopUiPanelModel& model,
                                     DesktopUiPanelActions& outActions)
    {
        outActions = {};
        if (!desktopUi.bind) return;

        const GakuImGuiAbi abi{
            IMGUI_VERSION_NUM,
            sizeof(ImGuiIO),
            sizeof(ImGuiStyle),
            sizeof(ImDrawVert),
            sizeof(ImDrawIdx),
            sizeof(ImWchar)
        };
        GakuDesktopUiBinding binding{};
        if (desktopUi.bind(&abi, sizeof(binding), &binding) != GAKU_OK ||
            !binding.imguiContext || !binding.alloc || !binding.free)
        {
            return;
        }

        ImGui::SetAllocatorFunctions(binding.alloc, binding.free, binding.allocatorUserData);
        ImGuiContext* prevCtx = ImGui::GetCurrentContext();
        ImGui::SetCurrentContext(static_cast<ImGuiContext*>(binding.imguiContext));
        struct RestoreContext
        {
            ImGuiContext* ctx;
            ~RestoreContext() { ImGui::SetCurrentContext(ctx); }
        } restore{prevCtx};

        bool isLightTheme = false;
        if (appearance && appearance->getAppearance)
        {
            GakuUiAppearanceV1 app{};
            if (appearance->getAppearance(sizeof(app), &app) == GAKU_OK)
            {
                isLightTheme = (app.theme == GAKU_UI_THEME_PAPER_AND_INK ||
                                app.theme == GAKU_UI_THEME_APPLE_LIGHT);
            }
        }

        const ImU32 iconColor = isLightTheme
            ? IM_COL32(0x51, 0x3B, 0xDF, 255)
            : IM_COL32(0xFF, 0xFF, 0xFF, 255);
        const ImVec4 brandAccent = isLightTheme
            ? ImVec4(0.318f, 0.231f, 0.875f, 1.0f)
            : ImVec4(0.635f, 0.569f, 1.0f, 1.0f);
        const ImVec4 okGreen = isLightTheme
            ? ImVec4(0.08f, 0.52f, 0.24f, 1.0f)
            : ImVec4(0.29f, 0.87f, 0.50f, 1.0f);
        const ImVec4 warnAmber = isLightTheme
            ? ImVec4(0.75f, 0.42f, 0.02f, 1.0f)
            : ImVec4(0.98f, 0.75f, 0.14f, 1.0f);
        const ImVec4 errRed = isLightTheme
            ? ImVec4(0.76f, 0.14f, 0.14f, 1.0f)
            : ImVec4(0.97f, 0.44f, 0.44f, 1.0f);
        const ImVec4 mutedText = ImGui::GetStyleColorVec4(ImGuiCol_TextDisabled);

        const DesktopUiStrings& s = GetDesktopUiStrings(model.language);

        // Header with SVG-matched vector icon + version badge
        const float iconSize = (std::max)(36.0f, ImGui::GetTextLineHeight() * 2.5f);
        ImGui::Dummy(ImVec2(iconSize, iconSize));
        DrawAutoToolsIcon(ImGui::GetWindowDrawList(), ImGui::GetItemRectMin(), iconSize, iconColor);

        ImGui::SameLine();
        ImGui::BeginGroup();
        ImGui::TextUnformatted("GakuAutoTools");
        ImGui::SameLine();
        ImGui::TextColored(brandAccent, "v%s", model.version ? model.version : kPluginVersion);
        ImGui::SameLine();
        ImGui::TextColored(mutedText, "· GakuLoader ABI v%u", GAKU_ABI_VERSION);
        ImGui::TextColored(mutedText, "%s", s.subtitle);
        ImGui::EndGroup();

        ImGui::Spacing();
        ImGui::Separator();
        ImGui::Spacing();

        // HTTP Server & Agent Activity
        const uint64_t nowMs = GetTickCount64();
        const bool agentHot = model.telemetry.inFlight > 0 ||
            (model.telemetry.hasLastRequest && nowMs >= model.telemetry.lastRequestTickMs &&
             (nowMs - model.telemetry.lastRequestTickMs) < 10000ULL);
        const std::string actText = FormatActivitySummary(model.telemetry, nowMs, s);

        ImGui::TextUnformatted(s.httpServerLabel);
        ImGui::SameLine();
        if (model.httpOnline)
            ImGui::TextColored(okGreen, "%s  127.0.0.1:%u", s.online, static_cast<unsigned>(model.port));
        else
            ImGui::TextColored(errRed, "%s", s.offline);
        ImGui::SameLine();
        ImGui::TextColored(mutedText, "(%s: %s)", s.authLabel, model.tokenAuthEnabled ? s.authToken : s.authOpenLoopback);

        ImGui::TextUnformatted(s.agentStateLabel);
        ImGui::SameLine();
        ImGui::TextColored(agentHot ? okGreen : (model.telemetry.hasLastRequest ? warnAmber : mutedText),
                           "%s", actText.c_str());
        ImGui::SameLine();
        ImGui::TextColored(mutedText, "· %s: %llu  %s: %llu",
                           s.totalLabel,
                           static_cast<unsigned long long>(model.telemetry.totalRequests),
                           s.errorsLabel,
                           static_cast<unsigned long long>(model.telemetry.failedRequests));

        if (model.telemetry.hasLastRequest)
        {
            const auto& last = model.telemetry.lastRequest;
            const std::string label = FormatRequestLabel(last);
            ImGui::TextUnformatted(s.lastRequestLabel);
            ImGui::SameLine();
            ImGui::TextColored(last.httpStatus >= 400 ? errRed : ImGui::GetStyleColorVec4(ImGuiCol_Text),
                               "[%s] %s -> %d (%ums)",
                               last.timeLabel.c_str(),
                               label.c_str(),
                               last.httpStatus,
                               static_cast<unsigned>(last.elapsedMs));
        }
        else
        {
            ImGui::TextColored(mutedText, "%s %s", s.lastRequestLabel, s.noneLabel);
        }

        ImGui::Spacing();
        ImGui::Separator();
        ImGui::Spacing();

        // Subsystems & quick controls
        ImGui::Text("%s: %s (%dx%d)  |  %s: %s  |  %s: %s  |  %s: %u",
                    s.windowLabel,
                    model.windowFound ? s.windowFound : s.windowPending,
                    model.clientWidth,
                    model.clientHeight,
                    s.uiProbeLabel,
                    model.runtimeReady ? s.ready : s.waiting,
                    s.hooksLabel,
                    model.virtualInputHooks ? s.active : s.disabled,
                    s.toolsLabel,
                    static_cast<unsigned>(model.registeredTools));

        if (model.frameProviderRegistered)
            ImGui::Text("%s: %s (%s)", s.frameSourceLabel, s.frameDelegated, model.frameProviderOwner.c_str());
        else
            ImGui::Text("%s: %s (%s)",
                        s.frameSourceLabel,
                        s.frameLazyPresent,
                        model.presentHookInstalled ? s.hookInstalled : s.standby);

        ImGui::Text("%s: %s (%s: %s, %s: %llu, %s: %llu)  |  %s: %s",
                    s.windowGuardLabel,
                    model.keepBottom ? s.keepBottomState : s.normalState,
                    s.hooksLabel,
                    model.windowGuardHooks ? s.active : s.partialState,
                    s.taskbarFixesLabel,
                    static_cast<unsigned long long>(model.taskbarEnsureCount),
                    s.blockedStealsLabel,
                    static_cast<unsigned long long>(model.blockedFocusSteals),
                    s.audioLabel,
                    model.audioMuted ? s.mutedState : s.audibleState);

        ImGui::Spacing();
        bool guard = model.inputGuard;
        if (ImGui::Checkbox(s.chkInputGuard, &guard))
            outActions.toggleInputGuard = true;

        bool keepBot = model.keepBottom;
        if (ImGui::Checkbox(s.chkKeepBottom, &keepBot))
            outActions.toggleKeepBottom = true;

        bool muted = model.audioMuted;
        if (ImGui::Checkbox(s.chkMuteAudio, &muted))
            outActions.toggleMute = true;

        if (!model.telemetry.recent.empty())
        {
            ImGui::Spacing();
            ImGui::TextUnformatted(s.recentTitle);
            const ImGuiTableFlags tFlags =
                ImGuiTableFlags_BordersInnerH |
                ImGuiTableFlags_RowBg |
                ImGuiTableFlags_SizingStretchProp;
            if (ImGui::BeginTable("##GakuAutoToolsRecentRequests", 4, tFlags, ImVec2(0.0f, 0.0f)))
            {
                ImGui::TableSetupColumn(s.colTime, ImGuiTableColumnFlags_WidthFixed, 70.0f);
                ImGui::TableSetupColumn(s.colEndpoint, ImGuiTableColumnFlags_WidthStretch);
                ImGui::TableSetupColumn(s.colStatus, ImGuiTableColumnFlags_WidthFixed, 56.0f);
                ImGui::TableSetupColumn(s.colLatency, ImGuiTableColumnFlags_WidthFixed, 68.0f);
                ImGui::TableHeadersRow();

                for (auto it = model.telemetry.recent.rbegin(); it != model.telemetry.recent.rend(); ++it)
                {
                    const auto& row = *it;
                    const std::string lbl = FormatRequestLabel(row);
                    ImGui::TableNextRow();
                    ImGui::TableSetColumnIndex(0);
                    ImGui::TextColored(mutedText, "%s", row.timeLabel.c_str());
                    ImGui::TableSetColumnIndex(1);
                    ImGui::TextUnformatted(lbl.c_str());
                    ImGui::TableSetColumnIndex(2);
                    ImGui::TextColored(row.httpStatus >= 400 ? errRed : okGreen, "%d", row.httpStatus);
                    ImGui::TableSetColumnIndex(3);
                    ImGui::Text("%ums", static_cast<unsigned>(row.elapsedMs));
                }
                ImGui::EndTable();
            }
        }
    }
}
