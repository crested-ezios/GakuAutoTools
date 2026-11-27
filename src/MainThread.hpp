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
    struct MainThreadTaskState
    {
        std::mutex mutex;
        std::condition_variable cv;
        bool done{false};
        std::function<void()> fn;
    };

    inline void MainThreadTrampoline(void* userData)
    {
        auto* holder = static_cast<std::shared_ptr<MainThreadTaskState>*>(userData);
        if (!holder) return;
        std::shared_ptr<MainThreadTaskState> state = std::move(*holder);
        delete holder;
        if (!state) return;

        if (state->fn)
        {
            try { state->fn(); }
            catch (...) {}
        }
        {
            std::lock_guard<std::mutex> lock(state->mutex);
            state->done = true;
        }
        state->cv.notify_all();
    }

    template <class Fn>
    inline bool RunOnMainThread(const GakuMainThreadService& mt,
                                const std::atomic<bool>& shuttingDown,
                                uint32_t timeoutMs,
                                Fn&& fn,
                                std::string& outError)
    {
        outError.clear();
        if (shuttingDown.load(std::memory_order_acquire))
        {
            outError = "Plugin is shutting down";
            return false;
        }
        if (mt.isMainThread && mt.isMainThread(mt.context))
        {
            fn();
            return true;
        }
        if (!mt.enqueue || !mt.context)
        {
            outError = "gakuloader.main-thread service unavailable";
            return false;
        }

        auto state = std::make_shared<MainThreadTaskState>();
        state->fn = std::forward<Fn>(fn);
        auto* holder = new std::shared_ptr<MainThreadTaskState>(state);

        const GakuStatus st = mt.enqueue(mt.context, &MainThreadTrampoline, holder);
        if (st != GAKU_OK)
        {
            delete holder;
            outError = "main-thread enqueue failed with status=" + std::to_string(st);
            return false;
        }

        const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(timeoutMs);
        std::unique_lock<std::mutex> lock(state->mutex);
        while (!state->done)
        {
            if (shuttingDown.load(std::memory_order_acquire))
            {
                outError = "Plugin is shutting down";
                return false;
            }
            if (std::chrono::steady_clock::now() >= deadline)
            {
                outError = "Timed out waiting for Unity main thread";
                return false;
            }
            state->cv.wait_for(lock, std::chrono::milliseconds(20));
        }
        return true;
    }
}
