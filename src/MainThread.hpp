#pragma once

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif

#include <windows.h>
#include "../include/GakuPlugin.h"

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <utility>

namespace GakuAutoTools
{
    enum class MainThreadTaskPhase : int
    {
        Pending = 0,
        Running = 1,
        Cancelled = 2,
        Done = 3,
    };

    enum class MainThreadRunStatus : int
    {
        Completed = 0,
        CancelledBeforeRun = 1,
        TimedOutWhileRunning = 2,
        ShuttingDown = 3,
        Unavailable = 4,
    };

    struct MainThreadTaskState
    {
        std::mutex mutex;
        std::condition_variable cv;
        bool done{false};
        std::atomic<int> phase{static_cast<int>(MainThreadTaskPhase::Pending)};
        std::function<void()> fn;
    };

    inline void MainThreadTrampoline(void* userData)
    {
        auto* holder = static_cast<std::shared_ptr<MainThreadTaskState>*>(userData);
        if (!holder) return;
        std::shared_ptr<MainThreadTaskState> state = std::move(*holder);
        delete holder;
        if (!state) return;

        int expected = static_cast<int>(MainThreadTaskPhase::Pending);
        if (!state->phase.compare_exchange_strong(
                expected, static_cast<int>(MainThreadTaskPhase::Running), std::memory_order_acq_rel))
        {
            {
                std::lock_guard<std::mutex> lock(state->mutex);
                state->fn = nullptr;
                state->done = true;
            }
            state->cv.notify_all();
            return;
        }

        if (state->fn)
        {
            try { state->fn(); }
            catch (...) {}
        }
        state->phase.store(static_cast<int>(MainThreadTaskPhase::Done), std::memory_order_release);
        {
            std::lock_guard<std::mutex> lock(state->mutex);
            state->fn = nullptr;
            state->done = true;
        }
        state->cv.notify_all();
    }

    template <class Fn>
    inline bool RunOnMainThread(const GakuMainThreadService& mt,
                                const std::atomic<bool>& shuttingDown,
                                uint32_t timeoutMs,
                                Fn&& fn,
                                std::string& outError,
                                MainThreadRunStatus* outStatus = nullptr)
    {
        outError.clear();
        if (outStatus) *outStatus = MainThreadRunStatus::Unavailable;
        if (shuttingDown.load(std::memory_order_acquire))
        {
            outError = "Plugin is shutting down";
            if (outStatus) *outStatus = MainThreadRunStatus::ShuttingDown;
            return false;
        }
        if (mt.isMainThread && mt.isMainThread(mt.context))
        {
            fn();
            if (outStatus) *outStatus = MainThreadRunStatus::Completed;
            return true;
        }
        if (!mt.enqueue || !mt.context)
        {
            outError = "gakuloader.main-thread service unavailable";
            if (outStatus) *outStatus = MainThreadRunStatus::Unavailable;
            return false;
        }

        auto state = std::make_shared<MainThreadTaskState>();
        state->fn = std::forward<Fn>(fn);
        auto* holder = new std::shared_ptr<MainThreadTaskState>(state);

        const GakuStatus st = mt.enqueue(mt.context, &MainThreadTrampoline, holder);
        if (st != GAKU_OK)
        {
            delete holder;
            state->fn = nullptr;
            outError = "main-thread enqueue failed with status=" + std::to_string(st);
            if (outStatus) *outStatus = MainThreadRunStatus::Unavailable;
            return false;
        }

        const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(timeoutMs);
        std::unique_lock<std::mutex> lock(state->mutex);
        while (!state->done)
        {
            const bool stopping = shuttingDown.load(std::memory_order_acquire);
            const bool timedOut = std::chrono::steady_clock::now() >= deadline;
            if (stopping || timedOut)
            {
                int expected = static_cast<int>(MainThreadTaskPhase::Pending);
                if (state->phase.compare_exchange_strong(
                        expected, static_cast<int>(MainThreadTaskPhase::Cancelled), std::memory_order_acq_rel))
                {
                    if (stopping)
                    {
                        outError = "Plugin is shutting down (cancelled before execution)";
                        if (outStatus) *outStatus = MainThreadRunStatus::ShuttingDown;
                    }
                    else
                    {
                        outError = "Timed out waiting for Unity main thread (cancelled before execution)";
                        if (outStatus) *outStatus = MainThreadRunStatus::CancelledBeforeRun;
                    }
                    return false;
                }
                if (expected == static_cast<int>(MainThreadTaskPhase::Done))
                {
                    break;
                }
                outError = stopping
                    ? "Plugin is shutting down while task is already running on Unity main thread"
                    : "Timed out while task is already running on Unity main thread";
                if (outStatus)
                {
                    *outStatus = stopping
                        ? MainThreadRunStatus::ShuttingDown
                        : MainThreadRunStatus::TimedOutWhileRunning;
                }
                return false;
            }
            state->cv.wait_for(lock, std::chrono::milliseconds(20));
        }
        if (outStatus) *outStatus = MainThreadRunStatus::Completed;
        return true;
    }
}
