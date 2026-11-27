#pragma once

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif

#include <windows.h>
#include "../include/GakuPlugin.h"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <mutex>
#include <string>
#include <utility>

namespace GakuAutoTools
{
    class VirtualInput
    {
    public:
        static constexpr int kMinClientWidth = 540;
        static constexpr int kMinClientHeight = 960;
        static constexpr int kMaxClientWidth = 1080;
        static constexpr int kMaxClientHeight = 1920;

        VirtualInput() = default;
        ~VirtualInput() { Shutdown(); }

        VirtualInput(const VirtualInput&) = delete;
        VirtualInput& operator=(const VirtualInput&) = delete;

        bool Initialize(const GakuHookService* hooks, bool installHooks, std::string& outError)
        {
            outError.clear();
            if (hooks)
                hooks_ = *hooks;
            else
                hooks_ = {};

            if (!installHooks)
            {
                hooksInstalled_ = false;
                return true;
            }
            if (!hooks_.acquireBatch || !hooks_.release || !hooks_.context)
            {
                outError = "gakuloader.hooks service unavailable";
                return false;
            }

            HMODULE user32 = GetModuleHandleW(L"user32.dll");
            if (!user32) user32 = LoadLibraryW(L"user32.dll");
            if (!user32)
            {
                outError = "Failed to load user32.dll";
                return false;
            }

            void* pGetCursorPos = reinterpret_cast<void*>(GetProcAddress(user32, "GetCursorPos"));
            void* pGetKeyState = reinterpret_cast<void*>(GetProcAddress(user32, "GetKeyState"));
            void* pGetAsyncKeyState = reinterpret_cast<void*>(GetProcAddress(user32, "GetAsyncKeyState"));
            if (!pGetCursorPos || !pGetKeyState || !pGetAsyncKeyState)
            {
                outError = "Failed to resolve user32 input APIs";
                return false;
            }

            s_instance_.store(this, std::memory_order_release);

            const GakuHookRequest requests[3] = {
                {pGetCursorPos, reinterpret_cast<void*>(&DetourGetCursorPos), reinterpret_cast<void**>(&s_origGetCursorPos_)},
                {pGetKeyState, reinterpret_cast<void*>(&DetourGetKeyState), reinterpret_cast<void**>(&s_origGetKeyState_)},
                {pGetAsyncKeyState, reinterpret_cast<void*>(&DetourGetAsyncKeyState), reinterpret_cast<void**>(&s_origGetAsyncKeyState_)},
            };

            const GakuStatus st = hooks_.acquireBatch(hooks_.context, 3, requests);
            if (st != GAKU_OK || !s_origGetCursorPos_ || !s_origGetKeyState_ || !s_origGetAsyncKeyState_)
            {
                s_origGetCursorPos_ = nullptr;
                s_origGetKeyState_ = nullptr;
                s_origGetAsyncKeyState_ = nullptr;
                if (s_instance_.load(std::memory_order_acquire) == this)
                    s_instance_.store(nullptr, std::memory_order_release);
                outError = "hooks.acquireBatch failed with status=" + std::to_string(st);
                return false;
            }

            targetGetCursorPos_ = pGetCursorPos;
            targetGetKeyState_ = pGetKeyState;
            targetGetAsyncKeyState_ = pGetAsyncKeyState;
            hooksInstalled_ = true;
            return true;
        }

        void Shutdown()
        {
            ClearSpoof();
            inputGuard_.store(false, std::memory_order_release);

            if (hooksInstalled_ && hooks_.release && hooks_.context)
            {
                if (targetGetAsyncKeyState_) hooks_.release(hooks_.context, targetGetAsyncKeyState_);
                if (targetGetKeyState_) hooks_.release(hooks_.context, targetGetKeyState_);
                if (targetGetCursorPos_) hooks_.release(hooks_.context, targetGetCursorPos_);
            }
            hooksInstalled_ = false;
            targetGetCursorPos_ = nullptr;
            targetGetKeyState_ = nullptr;
            targetGetAsyncKeyState_ = nullptr;
            s_origGetCursorPos_ = nullptr;
            s_origGetKeyState_ = nullptr;
            s_origGetAsyncKeyState_ = nullptr;
            if (s_instance_.load(std::memory_order_acquire) == this)
                s_instance_.store(nullptr, std::memory_order_release);
        }

        bool HooksInstalled() const noexcept { return hooksInstalled_; }

        void SetUnityThreadId(DWORD tid) noexcept
        {
            if (tid != 0)
                unityThreadId_.store(tid, std::memory_order_release);
        }

        DWORD GetUnityThreadId() const noexcept
        {
            return unityThreadId_.load(std::memory_order_acquire);
        }

        void SetTargetWindowForTest(HWND hwnd, DWORD threadId) noexcept
        {
            testWindow_.store(hwnd, std::memory_order_release);
            if (threadId != 0)
                unityThreadId_.store(threadId, std::memory_order_release);
        }

        void SetInputGuard(bool enabled) noexcept
        {
            inputGuard_.store(enabled, std::memory_order_release);
        }

        bool IsInputGuardEnabled() const noexcept
        {
            return inputGuard_.load(std::memory_order_acquire);
        }

        HWND FindUnityWindow() const noexcept
        {
            if (HWND forced = testWindow_.load(std::memory_order_acquire))
            {
                if (IsWindow(forced)) return forced;
            }

            const DWORD selfPid = GetCurrentProcessId();
            HWND hwnd = FindWindowW(L"UnityWndClass", L"gakumas");
            if (hwnd)
            {
                DWORD pid = 0;
                const DWORD tid = GetWindowThreadProcessId(hwnd, &pid);
                if (pid == selfPid && IsWindow(hwnd))
                {
                    if (unityThreadId_.load(std::memory_order_acquire) == 0 && tid != 0)
                        unityThreadId_.store(tid, std::memory_order_release);
                    return hwnd;
                }
            }

            HWND candidate = nullptr;
            while ((candidate = FindWindowExW(nullptr, candidate, L"UnityWndClass", nullptr)) != nullptr)
            {
                DWORD pid = 0;
                const DWORD tid = GetWindowThreadProcessId(candidate, &pid);
                if (pid == selfPid && IsWindow(candidate))
                {
                    if (unityThreadId_.load(std::memory_order_acquire) == 0 && tid != 0)
                        unityThreadId_.store(tid, std::memory_order_release);
                    return candidate;
                }
            }
            return nullptr;
        }

        bool GetClientSize(int& outW, int& outH) const noexcept
        {
            outW = 0;
            outH = 0;
            HWND hwnd = FindUnityWindow();
            if (!hwnd) return false;
            RECT rc{};
            if (!GetClientRect(hwnd, &rc)) return false;
            outW = static_cast<int>(rc.right - rc.left);
            outH = static_cast<int>(rc.bottom - rc.top);
            return outW > 0 && outH > 0;
        }

        bool ResizeClient(int width, int height,
                          std::pair<int, int>& outBefore, std::pair<int, int>& outAfter,
                          std::string& outError)
        {
            outError.clear();
            HWND hwnd = FindUnityWindow();
            if (!hwnd)
            {
                outError = "Unity window not found";
                return false;
            }

            RECT cli{}, win{};
            if (!GetClientRect(hwnd, &cli) || !GetWindowRect(hwnd, &win))
            {
                outError = "Failed to query window bounds";
                return false;
            }
            outBefore = {static_cast<int>(cli.right - cli.left), static_cast<int>(cli.bottom - cli.top)};

            if (width <= 0 || height <= 0)
            {
                outError = "Invalid target window size";
                return false;
            }

            if (outBefore.first == width && outBefore.second == height)
            {
                outAfter = outBefore;
                return true;
            }

            const int frameW = static_cast<int>((win.right - win.left) - (cli.right - cli.left));
            const int frameH = static_cast<int>((win.bottom - win.top) - (cli.bottom - cli.top));

            RECT work{};
            if (!SystemParametersInfoW(SPI_GETWORKAREA, 0, &work, 0))
            {
                work.left = 0;
                work.top = 0;
            }

            SetWindowPos(hwnd, nullptr, work.left, work.top, width + frameW, height + frameH,
                SWP_NOZORDER | SWP_NOACTIVATE);

            RECT afterRc{};
            if (!GetClientRect(hwnd, &afterRc))
            {
                outError = "Failed to query resized client bounds";
                return false;
            }
            outAfter = {static_cast<int>(afterRc.right - afterRc.left), static_cast<int>(afterRc.bottom - afterRc.top)};
            return true;
        }

        bool FitWindow9x16(std::pair<int, int>& outBefore, std::pair<int, int>& outAfter, std::string& outError)
        {
            outError.clear();
            HWND hwnd = FindUnityWindow();
            if (!hwnd)
            {
                outError = "Unity window not found";
                return false;
            }

            RECT cli{}, win{}, work{};
            if (!GetClientRect(hwnd, &cli) || !GetWindowRect(hwnd, &win) ||
                !SystemParametersInfoW(SPI_GETWORKAREA, 0, &work, 0))
            {
                outError = "Failed to query display work area";
                return false;
            }

            const int frameH = static_cast<int>((win.bottom - win.top) - (cli.bottom - cli.top));
            const int workH = static_cast<int>(work.bottom - work.top);
            const int targetH = (std::min)(workH - frameH, kMaxClientHeight);
            const int targetW = static_cast<int>(std::lround(static_cast<double>(targetH) * 9.0 / 16.0));
            if (targetW < kMinClientWidth || targetH < kMinClientHeight)
            {
                outError = "Display work area too small for minimum 540x960 game client";
                return false;
            }
            return ResizeClient(targetW, targetH, outBefore, outAfter, outError);
        }

        bool Tap(int clientX, int clientY, int holdMs, bool activate, std::string& outError)
        {
            outError.clear();
            std::lock_guard<std::mutex> lock(gestureMutex_);

            HWND hwnd = FindUnityWindow();
            if (!hwnd)
            {
                outError = "Unity window not found";
                return false;
            }

            RECT rc{};
            if (!GetClientRect(hwnd, &rc) || rc.right <= 0 || rc.bottom <= 0)
            {
                outError = "Invalid Unity client rect";
                return false;
            }

            const int cx = std::clamp(clientX, 0, static_cast<int>(rc.right - 1));
            const int cy = std::clamp(clientY, 0, static_cast<int>(rc.bottom - 1));
            POINT screenPt{cx, cy};
            if (!ClientToScreen(hwnd, &screenPt))
            {
                outError = "ClientToScreen failed";
                return false;
            }

            const int clampedHold = std::clamp(holdMs, 10, 5000);

            SpoofScope scope(*this);
            SetSpoofState(screenPt, false, true);

            if (activate)
            {
                PostMessageW(hwnd, WM_ACTIVATE, WA_ACTIVE, 0);
                PostMessageW(hwnd, WM_SETFOCUS, 0, 0);
            }

            PostMessageW(hwnd, WM_MOUSEMOVE, 0, MAKELPARAM(cx, cy));
            Sleep(12);

            SetSpoofState(screenPt, true, true);
            PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, MAKELPARAM(cx, cy));
            Sleep(clampedHold);

            SetSpoofState(screenPt, false, true);
            PostMessageW(hwnd, WM_LBUTTONUP, 0, MAKELPARAM(cx, cy));
            Sleep(16);
            return true;
        }

        bool Swipe(int x1, int y1, int x2, int y2, int durationMs, int holdMs, int fps, bool activate, std::string& outError)
        {
            outError.clear();
            std::lock_guard<std::mutex> lock(gestureMutex_);

            HWND hwnd = FindUnityWindow();
            if (!hwnd)
            {
                outError = "Unity window not found";
                return false;
            }

            RECT rc{};
            if (!GetClientRect(hwnd, &rc) || rc.right <= 0 || rc.bottom <= 0)
            {
                outError = "Invalid Unity client rect";
                return false;
            }

            const int maxX = static_cast<int>(rc.right - 1);
            const int maxY = static_cast<int>(rc.bottom - 1);
            const int sx = std::clamp(x1, 0, maxX);
            const int sy = std::clamp(y1, 0, maxY);
            const int ex = std::clamp(x2, 0, maxX);
            const int ey = std::clamp(y2, 0, maxY);

            const int clampedDur = std::clamp(durationMs, 10, 10000);
            const int clampedHold = std::clamp(holdMs, 0, 5000);
            const int clampedFps = std::clamp(fps, 15, 120);
            const int steps = (std::max)(2, (clampedDur * clampedFps + 999) / 1000);
            const int stepSleepMs = (std::max)(1, clampedDur / steps);

            POINT startScreen{sx, sy};
            if (!ClientToScreen(hwnd, &startScreen))
            {
                outError = "ClientToScreen failed";
                return false;
            }

            SpoofScope scope(*this);
            SetSpoofState(startScreen, false, true);

            if (activate)
            {
                PostMessageW(hwnd, WM_ACTIVATE, WA_ACTIVE, 0);
                PostMessageW(hwnd, WM_SETFOCUS, 0, 0);
            }

            PostMessageW(hwnd, WM_MOUSEMOVE, 0, MAKELPARAM(sx, sy));
            Sleep(12);

            SetSpoofState(startScreen, true, true);
            PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, MAKELPARAM(sx, sy));

            for (int i = 1; i <= steps; ++i)
            {
                const double t = static_cast<double>(i) / static_cast<double>(steps);
                const int ix = static_cast<int>(std::lround(sx + (ex - sx) * t));
                const int iy = static_cast<int>(std::lround(sy + (ey - sy) * t));
                POINT stepScreen{ix, iy};
                ClientToScreen(hwnd, &stepScreen);
                SetSpoofState(stepScreen, true, true);
                PostMessageW(hwnd, WM_MOUSEMOVE, MK_LBUTTON, MAKELPARAM(ix, iy));
                Sleep(stepSleepMs);
            }

            if (clampedHold > 0)
            {
                POINT endScreen{ex, ey};
                ClientToScreen(hwnd, &endScreen);
                SetSpoofState(endScreen, true, true);
                const int holdStepMs = (std::max)(1, 1000 / clampedFps);
                const ULONGLONG deadline = GetTickCount64() + static_cast<ULONGLONG>(clampedHold);
                while (GetTickCount64() < deadline)
                {
                    PostMessageW(hwnd, WM_MOUSEMOVE, MK_LBUTTON, MAKELPARAM(ex, ey));
                    Sleep(holdStepMs);
                }
                PostMessageW(hwnd, WM_MOUSEMOVE, MK_LBUTTON, MAKELPARAM(ex, ey));
            }

            POINT endScreen{ex, ey};
            ClientToScreen(hwnd, &endScreen);
            SetSpoofState(endScreen, false, true);
            PostMessageW(hwnd, WM_LBUTTONUP, 0, MAKELPARAM(ex, ey));
            Sleep(16);
            return true;
        }

    private:
        struct SpoofScope
        {
            VirtualInput& owner;
            explicit SpoofScope(VirtualInput& o) noexcept : owner(o) {}
            ~SpoofScope() { owner.ClearSpoof(); }
        };

        void SetSpoofState(POINT screenPt, bool leftDown, bool active) noexcept
        {
            spoofScreenX_.store(screenPt.x, std::memory_order_relaxed);
            spoofScreenY_.store(screenPt.y, std::memory_order_relaxed);
            spoofLeftDown_.store(leftDown, std::memory_order_relaxed);
            spoofActive_.store(active, std::memory_order_release);
        }

        void ClearSpoof() noexcept
        {
            spoofActive_.store(false, std::memory_order_release);
            spoofLeftDown_.store(false, std::memory_order_release);
        }

        bool IsUnityThread() const noexcept
        {
            const DWORD tid = unityThreadId_.load(std::memory_order_acquire);
            return tid != 0 && GetCurrentThreadId() == tid;
        }

        static BOOL WINAPI DetourGetCursorPos(LPPOINT lpPoint)
        {
            VirtualInput* self = s_instance_.load(std::memory_order_acquire);
            if (self && self->IsUnityThread() && self->spoofActive_.load(std::memory_order_acquire))
            {
                if (!lpPoint)
                {
                    SetLastError(ERROR_INVALID_PARAMETER);
                    return FALSE;
                }
                lpPoint->x = self->spoofScreenX_.load(std::memory_order_relaxed);
                lpPoint->y = self->spoofScreenY_.load(std::memory_order_relaxed);
                return TRUE;
            }
            return s_origGetCursorPos_ ? s_origGetCursorPos_(lpPoint) : ::GetCursorPos(lpPoint);
        }

        static SHORT WINAPI DetourGetKeyState(int vKey)
        {
            VirtualInput* self = s_instance_.load(std::memory_order_acquire);
            if (self && vKey == VK_LBUTTON && self->IsUnityThread())
            {
                if (self->spoofActive_.load(std::memory_order_acquire))
                    return self->spoofLeftDown_.load(std::memory_order_acquire) ? static_cast<SHORT>(0x8000) : 0;
                if (self->inputGuard_.load(std::memory_order_acquire))
                    return 0;
            }
            return s_origGetKeyState_ ? s_origGetKeyState_(vKey) : ::GetKeyState(vKey);
        }

        static SHORT WINAPI DetourGetAsyncKeyState(int vKey)
        {
            VirtualInput* self = s_instance_.load(std::memory_order_acquire);
            if (self && vKey == VK_LBUTTON && self->IsUnityThread())
            {
                if (self->spoofActive_.load(std::memory_order_acquire))
                    return self->spoofLeftDown_.load(std::memory_order_acquire) ? static_cast<SHORT>(0x8000) : 0;
                if (self->inputGuard_.load(std::memory_order_acquire))
                    return 0;
            }
            return s_origGetAsyncKeyState_ ? s_origGetAsyncKeyState_(vKey) : ::GetAsyncKeyState(vKey);
        }

        using GetCursorPosFn = BOOL(WINAPI*)(LPPOINT);
        using GetKeyStateFn = SHORT(WINAPI*)(int);
        using GetAsyncKeyStateFn = SHORT(WINAPI*)(int);

        inline static std::atomic<VirtualInput*> s_instance_{nullptr};
        inline static GetCursorPosFn s_origGetCursorPos_{nullptr};
        inline static GetKeyStateFn s_origGetKeyState_{nullptr};
        inline static GetAsyncKeyStateFn s_origGetAsyncKeyState_{nullptr};

        GakuHookService hooks_{};
        bool hooksInstalled_{false};
        void* targetGetCursorPos_{nullptr};
        void* targetGetKeyState_{nullptr};
        void* targetGetAsyncKeyState_{nullptr};

        std::mutex gestureMutex_;
        std::atomic<HWND> testWindow_{nullptr};
        mutable std::atomic<DWORD> unityThreadId_{0};
        std::atomic<bool> inputGuard_{false};
        std::atomic<bool> spoofActive_{false};
        std::atomic<bool> spoofLeftDown_{false};
        std::atomic<LONG> spoofScreenX_{0};
        std::atomic<LONG> spoofScreenY_{0};
    };
}
