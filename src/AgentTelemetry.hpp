// SPDX-License-Identifier: MIT
#pragma once

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

#include <cstdint>
#include <cstdio>
#include <deque>
#include <mutex>
#include <string>
#include <vector>

namespace GakuAutoTools
{
    struct AgentRequestEntry
    {
        uint64_t seq{0};
        std::string timeLabel;
        std::string method;
        std::string path;
        std::string toolName;
        int httpStatus{200};
        uint32_t elapsedMs{0};
    };

    struct AgentTelemetrySnapshot
    {
        uint64_t inFlight{0};
        uint64_t totalRequests{0};
        uint64_t failedRequests{0};
        uint64_t lastRequestTickMs{0};
        bool hasLastRequest{false};
        AgentRequestEntry lastRequest{};
        std::vector<AgentRequestEntry> recent;
    };

    /**
     * Thread-safe HTTP / Agent request telemetry ring buffer for /status and the F1 Desktop UI.
     */
    class AgentTelemetry
    {
    public:
        static constexpr size_t kMaxRecent = 12;

        void BeginRequest() noexcept
        {
            std::lock_guard<std::mutex> lock(mu_);
            ++inFlight_;
        }

        void EndRequest(const std::string& method,
                        const std::string& path,
                        const std::string& toolName,
                        int httpStatus,
                        uint32_t elapsedMs) noexcept
        {
            const uint64_t nowTick = GetTickCount64();
            SYSTEMTIME st{};
            GetLocalTime(&st);
            char timeBuf[16]{};
            std::snprintf(timeBuf, sizeof(timeBuf), "%02u:%02u:%02u",
                          static_cast<unsigned>(st.wHour),
                          static_cast<unsigned>(st.wMinute),
                          static_cast<unsigned>(st.wSecond));

            std::lock_guard<std::mutex> lock(mu_);
            if (inFlight_ > 0) --inFlight_;
            ++totalRequests_;
            if (httpStatus >= 400) ++failedRequests_;
            ++seq_;
            lastRequestTickMs_ = nowTick;

            AgentRequestEntry entry{};
            entry.seq = seq_;
            entry.timeLabel = timeBuf;
            entry.method = method;
            entry.path = path;
            entry.toolName = toolName;
            entry.httpStatus = httpStatus;
            entry.elapsedMs = elapsedMs;

            lastRequest_ = entry;
            hasLastRequest_ = true;
            recent_.push_back(std::move(entry));
            while (recent_.size() > kMaxRecent)
                recent_.pop_front();
        }

        void ClearRecent() noexcept
        {
            std::lock_guard<std::mutex> lock(mu_);
            recent_.clear();
            hasLastRequest_ = false;
            lastRequest_ = {};
        }

        AgentTelemetrySnapshot Snapshot() const
        {
            std::lock_guard<std::mutex> lock(mu_);
            AgentTelemetrySnapshot snap{};
            snap.inFlight = inFlight_;
            snap.totalRequests = totalRequests_;
            snap.failedRequests = failedRequests_;
            snap.lastRequestTickMs = lastRequestTickMs_;
            snap.hasLastRequest = hasLastRequest_;
            snap.lastRequest = lastRequest_;
            snap.recent.assign(recent_.begin(), recent_.end());
            return snap;
        }

    private:
        mutable std::mutex mu_;
        uint64_t inFlight_{0};
        uint64_t totalRequests_{0};
        uint64_t failedRequests_{0};
        uint64_t seq_{0};
        uint64_t lastRequestTickMs_{0};
        bool hasLastRequest_{false};
        AgentRequestEntry lastRequest_{};
        std::deque<AgentRequestEntry> recent_;
    };
}
