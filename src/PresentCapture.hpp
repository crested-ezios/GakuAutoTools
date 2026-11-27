#pragma once

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif

#include <windows.h>
#include <d3d11.h>
#include <dxgi.h>
#include <wrl/client.h>

#include "../include/GakuPlugin.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <functional>
#include <mutex>
#include <string>
#include <vector>

namespace GakuAutoTools
{
    class PresentCapture
    {
    public:
        using WindowFinderFn = std::function<HWND()>;
        using PresentFn = HRESULT(STDMETHODCALLTYPE*)(IDXGISwapChain*, UINT, UINT);

        PresentCapture() = default;
        ~PresentCapture() { Shutdown(); }

        PresentCapture(const PresentCapture&) = delete;
        PresentCapture& operator=(const PresentCapture&) = delete;

        void Initialize(const GakuHookService* hooks, WindowFinderFn findWindow)
        {
            std::lock_guard<std::mutex> lock(hookMutex_);
            if (hooks) hooks_ = *hooks;
            else hooks_ = {};
            findWindow_ = std::move(findWindow);
            shuttingDown_.store(false, std::memory_order_release);
        }

        void BeginShutdown() noexcept
        {
            shuttingDown_.store(true, std::memory_order_release);
            captureArmed_.store(false, std::memory_order_release);
            {
                std::lock_guard<std::mutex> lock(presentMutex_);
                armed_ = false;
                failed_ = true;
                error_ = "Plugin is shutting down";
            }
            cv_.notify_all();
        }

        void Shutdown()
        {
            BeginShutdown();

            std::lock_guard<std::mutex> lock(hookMutex_);
            if (s_instance_.load(std::memory_order_acquire) == this)
                s_instance_.store(nullptr, std::memory_order_release);
            if (hookInstalled_.load(std::memory_order_acquire) && presentTarget_ && hooks_.release && hooks_.context)
                hooks_.release(hooks_.context, presentTarget_);
            hookInstalled_.store(false, std::memory_order_release);
            presentTarget_ = nullptr;
            s_origPresent_.store(nullptr, std::memory_order_release);

            std::lock_guard<std::mutex> pLock(presentMutex_);
            ReleasePoolLocked();
        }

        bool IsHookInstalled() const noexcept
        {
            return hookInstalled_.load(std::memory_order_acquire);
        }

        static bool IsSupportedDxgiFormat(DXGI_FORMAT fmt) noexcept
        {
            switch (fmt)
            {
            case DXGI_FORMAT_B8G8R8A8_UNORM:
            case DXGI_FORMAT_B8G8R8A8_UNORM_SRGB:
            case DXGI_FORMAT_B8G8R8A8_TYPELESS:
            case DXGI_FORMAT_R8G8B8A8_UNORM:
            case DXGI_FORMAT_R8G8B8A8_UNORM_SRGB:
            case DXGI_FORMAT_R8G8B8A8_TYPELESS:
            case DXGI_FORMAT_R10G10B10A2_UNORM:
            case DXGI_FORMAT_R16G16B16A16_FLOAT:
            case DXGI_FORMAT_R16G16B16A16_TYPELESS:
                return true;
            default:
                return false;
            }
        }

        static DXGI_FORMAT ResolveCopyFormat(DXGI_FORMAT fmt) noexcept
        {
            switch (fmt)
            {
            case DXGI_FORMAT_B8G8R8A8_TYPELESS: return DXGI_FORMAT_B8G8R8A8_UNORM;
            case DXGI_FORMAT_R8G8B8A8_TYPELESS: return DXGI_FORMAT_R8G8B8A8_UNORM;
            case DXGI_FORMAT_R16G16B16A16_TYPELESS: return DXGI_FORMAT_R16G16B16A16_FLOAT;
            default: return fmt;
            }
        }

        static bool UnpackDxgiToBgr24(DXGI_FORMAT fmt, uint32_t width, uint32_t height,
                                        const uint8_t* srcBase, size_t srcRowPitch,
                                        std::vector<uint8_t>& outBgr)
        {
            if (!srcBase || width == 0 || height == 0) return false;
            const DXGI_FORMAT resolved = ResolveCopyFormat(fmt);
            const size_t w = static_cast<size_t>(width);
            const size_t h = static_cast<size_t>(height);
            if (w > (SIZE_MAX / 8u) / h) return false;

            const size_t minPitch = (resolved == DXGI_FORMAT_R16G16B16A16_FLOAT) ? (w * 8u) : (w * 4u);
            if (srcRowPitch < minPitch) return false;

            const size_t dstPitch = w * 3u;
            outBgr.resize(dstPitch * h);

            if (resolved == DXGI_FORMAT_B8G8R8A8_UNORM || resolved == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB)
            {
                for (uint32_t y = 0; y < height; ++y)
                {
                    const uint8_t* sRow = srcBase + static_cast<size_t>(y) * srcRowPitch;
                    uint8_t* dRow = outBgr.data() + static_cast<size_t>(y) * dstPitch;
                    for (uint32_t x = 0; x < width; ++x)
                    {
                        const size_t s = static_cast<size_t>(x) * 4u;
                        const size_t d = static_cast<size_t>(x) * 3u;
                        dRow[d + 0] = sRow[s + 0];
                        dRow[d + 1] = sRow[s + 1];
                        dRow[d + 2] = sRow[s + 2];
                    }
                }
                return true;
            }

            if (resolved == DXGI_FORMAT_R8G8B8A8_UNORM || resolved == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB)
            {
                for (uint32_t y = 0; y < height; ++y)
                {
                    const uint8_t* sRow = srcBase + static_cast<size_t>(y) * srcRowPitch;
                    uint8_t* dRow = outBgr.data() + static_cast<size_t>(y) * dstPitch;
                    for (uint32_t x = 0; x < width; ++x)
                    {
                        const size_t s = static_cast<size_t>(x) * 4u;
                        const size_t d = static_cast<size_t>(x) * 3u;
                        dRow[d + 0] = sRow[s + 2];
                        dRow[d + 1] = sRow[s + 1];
                        dRow[d + 2] = sRow[s + 0];
                    }
                }
                return true;
            }

            if (resolved == DXGI_FORMAT_R10G10B10A2_UNORM)
            {
                for (uint32_t y = 0; y < height; ++y)
                {
                    const uint32_t* sRow = reinterpret_cast<const uint32_t*>(
                        srcBase + static_cast<size_t>(y) * srcRowPitch);
                    uint8_t* dRow = outBgr.data() + static_cast<size_t>(y) * dstPitch;
                    for (uint32_t x = 0; x < width; ++x)
                    {
                        const uint32_t p = sRow[x];
                        const uint8_t r = static_cast<uint8_t>(((p & 0x3FFu) * 255u + 511u) / 1023u);
                        const uint8_t g = static_cast<uint8_t>((((p >> 10) & 0x3FFu) * 255u + 511u) / 1023u);
                        const uint8_t b = static_cast<uint8_t>((((p >> 20) & 0x3FFu) * 255u + 511u) / 1023u);
                        const size_t d = static_cast<size_t>(x) * 3u;
                        dRow[d + 0] = b;
                        dRow[d + 1] = g;
                        dRow[d + 2] = r;
                    }
                }
                return true;
            }

            if (resolved == DXGI_FORMAT_R16G16B16A16_FLOAT)
            {
                for (uint32_t y = 0; y < height; ++y)
                {
                    const uint16_t* sRow = reinterpret_cast<const uint16_t*>(
                        srcBase + static_cast<size_t>(y) * srcRowPitch);
                    uint8_t* dRow = outBgr.data() + static_cast<size_t>(y) * dstPitch;
                    for (uint32_t x = 0; x < width; ++x)
                    {
                        const size_t s = static_cast<size_t>(x) * 4u;
                        const size_t d = static_cast<size_t>(x) * 3u;
                        dRow[d + 0] = LinearToSrgbByte(HalfToFloat(sRow[s + 2]));
                        dRow[d + 1] = LinearToSrgbByte(HalfToFloat(sRow[s + 1]));
                        dRow[d + 2] = LinearToSrgbByte(HalfToFloat(sRow[s + 0]));
                    }
                }
                return true;
            }

            return false;
        }

        static bool ResizeBgr24(const uint8_t* src, uint32_t srcW, uint32_t srcH,
                                uint32_t dstW, uint32_t dstH, std::vector<uint8_t>& outBgr)
        {
            if (!src || srcW == 0 || srcH == 0 || dstW == 0 || dstH == 0) return false;
            if (static_cast<size_t>(dstW) > (SIZE_MAX / 3u) / static_cast<size_t>(dstH)) return false;

            const size_t dstPitch = static_cast<size_t>(dstW) * 3u;
            const size_t srcPitch = static_cast<size_t>(srcW) * 3u;
            outBgr.resize(dstPitch * static_cast<size_t>(dstH));

            if (srcW == dstW && srcH == dstH)
            {
                std::memcpy(outBgr.data(), src, outBgr.size());
                return true;
            }

            if (dstW <= srcW && dstH <= srcH)
            {
                // Box average for downscaling
                for (uint32_t dy = 0; dy < dstH; ++dy)
                {
                    const uint32_t sy0 = static_cast<uint32_t>((static_cast<uint64_t>(dy) * srcH) / dstH);
                    const uint32_t sy1 = (std::max)(sy0 + 1u,
                        static_cast<uint32_t>((static_cast<uint64_t>(dy + 1u) * srcH) / dstH));
                    uint8_t* dRow = outBgr.data() + static_cast<size_t>(dy) * dstPitch;

                    for (uint32_t dx = 0; dx < dstW; ++dx)
                    {
                        const uint32_t sx0 = static_cast<uint32_t>((static_cast<uint64_t>(dx) * srcW) / dstW);
                        const uint32_t sx1 = (std::max)(sx0 + 1u,
                            static_cast<uint32_t>((static_cast<uint64_t>(dx + 1u) * srcW) / dstW));

                        uint32_t sumB = 0, sumG = 0, sumR = 0, count = 0;
                        for (uint32_t sy = sy0; sy < sy1 && sy < srcH; ++sy)
                        {
                            const uint8_t* sRow = src + static_cast<size_t>(sy) * srcPitch;
                            for (uint32_t sx = sx0; sx < sx1 && sx < srcW; ++sx)
                            {
                                const size_t s = static_cast<size_t>(sx) * 3u;
                                sumB += sRow[s + 0];
                                sumG += sRow[s + 1];
                                sumR += sRow[s + 2];
                                ++count;
                            }
                        }
                        const size_t d = static_cast<size_t>(dx) * 3u;
                        dRow[d + 0] = static_cast<uint8_t>((sumB + count / 2u) / count);
                        dRow[d + 1] = static_cast<uint8_t>((sumG + count / 2u) / count);
                        dRow[d + 2] = static_cast<uint8_t>((sumR + count / 2u) / count);
                    }
                }
                return true;
            }

            // Nearest-neighbor for upscaling or mixed scaling
            for (uint32_t dy = 0; dy < dstH; ++dy)
            {
                const uint32_t sy = (std::min)(srcH - 1u,
                    static_cast<uint32_t>((static_cast<uint64_t>(dy) * srcH) / dstH));
                const uint8_t* sRow = src + static_cast<size_t>(sy) * srcPitch;
                uint8_t* dRow = outBgr.data() + static_cast<size_t>(dy) * dstPitch;
                for (uint32_t dx = 0; dx < dstW; ++dx)
                {
                    const uint32_t sx = (std::min)(srcW - 1u,
                        static_cast<uint32_t>((static_cast<uint64_t>(dx) * srcW) / dstW));
                    const size_t s = static_cast<size_t>(sx) * 3u;
                    const size_t d = static_cast<size_t>(dx) * 3u;
                    dRow[d + 0] = sRow[s + 0];
                    dRow[d + 1] = sRow[s + 1];
                    dRow[d + 2] = sRow[s + 2];
                }
            }
            return true;
        }

        bool CaptureBgr24(uint32_t reqW, uint32_t reqH,
                          std::vector<uint8_t>& outBgr,
                          uint32_t& outW, uint32_t& outH,
                          uint64_t& outUnityFrame,
                          std::string& outError)
        {
            outBgr.clear();
            outW = 0;
            outH = 0;
            outUnityFrame = 0;
            outError.clear();

            if (shuttingDown_.load(std::memory_order_acquire))
            {
                outError = "Plugin is shutting down";
                return false;
            }

            if (!EnsureHookInstalled(outError))
                return false;

            std::lock_guard<std::mutex> opLock(captureOpMutex_);
            std::unique_lock<std::mutex> lock(presentMutex_);
            reqW_ = reqW;
            reqH_ = reqH;
            ready_ = false;
            failed_ = false;
            error_.clear();
            armed_ = true;
            captureArmed_.store(true, std::memory_order_release);

            const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(1500);
            while (!ready_ && !failed_ && !shuttingDown_.load(std::memory_order_acquire))
            {
                if (cv_.wait_until(lock, deadline) == std::cv_status::timeout)
                    break;
            }

            captureArmed_.store(false, std::memory_order_release);
            armed_ = false;

            if (shuttingDown_.load(std::memory_order_acquire))
            {
                outError = "Present capture cancelled during shutdown";
                return false;
            }
            if (failed_)
            {
                outError = error_.empty() ? "Present backbuffer capture failed" : error_;
                return false;
            }
            if (!ready_)
            {
                outError = "Timed out waiting for IDXGISwapChain::Present frame";
                return false;
            }

            outBgr = std::move(capturedBgr_);
            outW = capturedW_;
            outH = capturedH_;
            outUnityFrame = capturedUnityFrame_;
            ready_ = false;
            return true;
        }

        bool SimulatePresentForTest(uint32_t srcW, uint32_t srcH, DXGI_FORMAT fmt,
                                    const uint8_t* srcBase, size_t srcRowPitch, uint64_t unityFrame)
        {
            std::lock_guard<std::mutex> lock(presentMutex_);
            if (!armed_) return false;
            const bool ok = ConvertAndPublishLocked(srcW, srcH, fmt, srcBase, srcRowPitch, unityFrame);
            cv_.notify_all();
            return ok;
        }

        // For unit tests that need to arm without a real D3D11 swapchain hook
        void ArmForTest(uint32_t reqW, uint32_t reqH)
        {
            std::lock_guard<std::mutex> lock(presentMutex_);
            reqW_ = reqW;
            reqH_ = reqH;
            ready_ = false;
            failed_ = false;
            error_.clear();
            armed_ = true;
            captureArmed_.store(true, std::memory_order_release);
        }

        bool ConsumeTestResult(std::vector<uint8_t>& outBgr, uint32_t& outW, uint32_t& outH,
                               uint64_t& outUnityFrame, std::string& outError)
        {
            std::lock_guard<std::mutex> lock(presentMutex_);
            if (failed_)
            {
                outError = error_;
                return false;
            }
            if (!ready_)
            {
                outError = "not ready";
                return false;
            }
            outBgr = std::move(capturedBgr_);
            outW = capturedW_;
            outH = capturedH_;
            outUnityFrame = capturedUnityFrame_;
            ready_ = false;
            return true;
        }

    private:
        using FnD3D11CreateDeviceAndSwapChain = HRESULT(WINAPI*)(
            IDXGIAdapter*, D3D_DRIVER_TYPE, HMODULE, UINT,
            const D3D_FEATURE_LEVEL*, UINT, UINT,
            const DXGI_SWAP_CHAIN_DESC*, IDXGISwapChain**,
            ID3D11Device**, D3D_FEATURE_LEVEL*, ID3D11DeviceContext**);

        static float HalfToFloat(uint16_t h) noexcept
        {
            const uint32_t sign = static_cast<uint32_t>(h & 0x8000u) << 16;
            const uint32_t exp = (h >> 10) & 0x1Fu;
            const uint32_t mant = h & 0x03FFu;
            uint32_t bits = 0;
            if (exp == 0)
            {
                if (mant == 0) bits = sign;
                else
                {
                    uint32_t m = mant;
                    int e = -1;
                    do { e++; m <<= 1; } while ((m & 0x0400u) == 0);
                    m &= 0x03FFu;
                    bits = sign | (static_cast<uint32_t>(127 - 15 - e) << 23) | (m << 13);
                }
            }
            else if (exp == 31)
            {
                bits = sign | 0x7F800000u | (mant << 13);
            }
            else
            {
                bits = sign | ((exp + (127 - 15)) << 23) | (mant << 13);
            }
            float f = 0.0f;
            std::memcpy(&f, &bits, sizeof(f));
            return f;
        }

        static uint8_t LinearToSrgbByte(float linear) noexcept
        {
            if (!std::isfinite(linear) || linear <= 0.0f) return 0u;
            if (linear >= 1.0f) return 255u;
            const float srgb = (linear <= 0.0031308f)
                ? (linear * 12.92f)
                : (1.055f * std::pow(linear, 1.0f / 2.4f) - 0.055f);
            const long v = std::lround(std::clamp(srgb, 0.0f, 1.0f) * 255.0f);
            return static_cast<uint8_t>(std::clamp(v, 0L, 255L));
        }

        static void ComputeTargetSize(uint32_t nativeW, uint32_t nativeH,
                                      uint32_t reqW, uint32_t reqH,
                                      uint32_t& outW, uint32_t& outH) noexcept
        {
            if (reqW == 0 && reqH == 0)
            {
                outW = nativeW;
                outH = nativeH;
                return;
            }
            if (reqW > 0 && reqH > 0)
            {
                outW = reqW;
                outH = reqH;
                return;
            }
            if (reqW > 0)
            {
                outW = reqW;
                outH = (std::max)(1u, static_cast<uint32_t>(
                    std::lround(static_cast<double>(nativeH) * static_cast<double>(reqW) / static_cast<double>(nativeW))));
                return;
            }
            outH = reqH;
            outW = (std::max)(1u, static_cast<uint32_t>(
                std::lround(static_cast<double>(nativeW) * static_cast<double>(reqH) / static_cast<double>(nativeH))));
        }

        bool EnsureHookInstalled(std::string& outError)
        {
            if (hookInstalled_.load(std::memory_order_acquire))
                return true;

            std::lock_guard<std::mutex> lock(hookMutex_);
            if (hookInstalled_.load(std::memory_order_acquire))
                return true;

            if (!hooks_.acquire || !hooks_.release || !hooks_.context)
            {
                outError = "gakuloader.hooks service unavailable for Present capture";
                return false;
            }

            if (!presentTarget_)
            {
                presentTarget_ = ResolvePresentAddress(outError);
                if (!presentTarget_)
                    return false;
            }

            s_instance_.store(this, std::memory_order_release);
            void* orig = nullptr;
            const GakuStatus st = hooks_.acquire(hooks_.context, presentTarget_,
                reinterpret_cast<void*>(&DetourPresent), &orig);
            if (st != GAKU_OK || !orig)
            {
                if (s_instance_.load(std::memory_order_acquire) == this)
                    s_instance_.store(nullptr, std::memory_order_release);
                outError = "Failed to acquire IDXGISwapChain::Present hook (status=" + std::to_string(st) + ")";
                return false;
            }

            s_origPresent_.store(reinterpret_cast<PresentFn>(orig), std::memory_order_release);
            hookInstalled_.store(true, std::memory_order_release);
            return true;
        }

        static void* ResolvePresentAddress(std::string& outError)
        {
            HMODULE d3d11 = GetModuleHandleW(L"d3d11.dll");
            if (!d3d11) d3d11 = LoadLibraryW(L"d3d11.dll");
            if (!d3d11)
            {
                outError = "d3d11.dll unavailable";
                return nullptr;
            }
            auto createFn = reinterpret_cast<FnD3D11CreateDeviceAndSwapChain>(
                GetProcAddress(d3d11, "D3D11CreateDeviceAndSwapChain"));
            if (!createFn)
            {
                outError = "D3D11CreateDeviceAndSwapChain export not found";
                return nullptr;
            }

            WNDCLASSW wc{};
            wc.lpfnWndProc = DefWindowProcW;
            wc.hInstance = GetModuleHandleW(nullptr);
            wc.lpszClassName = L"GakuAutoToolsDummyDxgi";
            RegisterClassW(&wc);
            HWND dummyHwnd = CreateWindowExW(0, wc.lpszClassName, L"", WS_OVERLAPPEDWINDOW,
                0, 0, 8, 8, nullptr, nullptr, wc.hInstance, nullptr);
            if (!dummyHwnd)
            {
                UnregisterClassW(wc.lpszClassName, wc.hInstance);
                outError = "Failed to create dummy DXGI window";
                return nullptr;
            }

            DXGI_SWAP_CHAIN_DESC sd{};
            sd.BufferCount = 1;
            sd.BufferDesc.Width = 8;
            sd.BufferDesc.Height = 8;
            sd.BufferDesc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
            sd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
            sd.OutputWindow = dummyHwnd;
            sd.SampleDesc.Count = 1;
            sd.Windowed = TRUE;
            sd.SwapEffect = DXGI_SWAP_EFFECT_DISCARD;

            Microsoft::WRL::ComPtr<IDXGISwapChain> dummySc;
            Microsoft::WRL::ComPtr<ID3D11Device> dummyDev;
            Microsoft::WRL::ComPtr<ID3D11DeviceContext> dummyCtx;
            D3D_FEATURE_LEVEL fl{};
            HRESULT hr = createFn(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0,
                nullptr, 0, D3D11_SDK_VERSION, &sd, dummySc.GetAddressOf(),
                dummyDev.GetAddressOf(), &fl, dummyCtx.GetAddressOf());
            if (FAILED(hr))
            {
                hr = createFn(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0,
                    nullptr, 0, D3D11_SDK_VERSION, &sd, dummySc.GetAddressOf(),
                    dummyDev.GetAddressOf(), &fl, dummyCtx.GetAddressOf());
            }

            void* target = nullptr;
            if (SUCCEEDED(hr) && dummySc)
            {
                void** vtbl = *reinterpret_cast<void***>(dummySc.Get());
                if (vtbl) target = vtbl[8]; // IDXGISwapChain::Present
            }

            dummyCtx.Reset();
            dummyDev.Reset();
            dummySc.Reset();
            DestroyWindow(dummyHwnd);
            UnregisterClassW(wc.lpszClassName, wc.hInstance);

            if (!target)
                outError = "Failed to resolve IDXGISwapChain::Present vtable slot";
            return target;
        }

        static HRESULT STDMETHODCALLTYPE DetourPresent(IDXGISwapChain* sc, UINT syncInterval, UINT flags)
        {
            if (PresentCapture* self = s_instance_.load(std::memory_order_acquire))
            {
                self->OnSwapChainPresent(sc);
            }
            const PresentFn orig = s_origPresent_.load(std::memory_order_acquire);
            return orig ? orig(sc, syncInterval, flags) : S_OK;
        }

        void OnSwapChainPresent(IDXGISwapChain* sc)
        {
            if (!sc || shuttingDown_.load(std::memory_order_acquire) ||
                !captureArmed_.load(std::memory_order_acquire))
            {
                return;
            }

            DXGI_SWAP_CHAIN_DESC desc{};
            if (FAILED(sc->GetDesc(&desc)) || !desc.OutputWindow) return;

            HWND expectedHwnd = findWindow_ ? findWindow_() : nullptr;
            if (!expectedHwnd || desc.OutputWindow != expectedHwnd) return;

            Microsoft::WRL::ComPtr<ID3D11Texture2D> backbuf;
            if (FAILED(sc->GetBuffer(0, __uuidof(ID3D11Texture2D),
                    reinterpret_cast<void**>(backbuf.GetAddressOf()))) || !backbuf)
            {
                return;
            }

            std::lock_guard<std::mutex> lock(presentMutex_);
            if (!armed_) return;

            if (!ReadbackBackbufferLocked(backbuf.Get()))
            {
                failed_ = true;
                armed_ = false;
                captureArmed_.store(false, std::memory_order_release);
                if (error_.empty()) error_ = "Swapchain D3D11 backbuffer readback failed";
            }
            cv_.notify_all();
        }

        bool ReadbackBackbufferLocked(ID3D11Texture2D* srcTex)
        {
            if (!srcTex) return false;
            D3D11_TEXTURE2D_DESC desc{};
            srcTex->GetDesc(&desc);
            if (desc.Width == 0 || desc.Height == 0 || !IsSupportedDxgiFormat(desc.Format))
            {
                error_ = "Unsupported swapchain pixel format";
                return false;
            }

            Microsoft::WRL::ComPtr<ID3D11Device> device;
            srcTex->GetDevice(device.GetAddressOf());
            if (!device) return false;

            Microsoft::WRL::ComPtr<ID3D11DeviceContext> ctx;
            device->GetImmediateContext(ctx.GetAddressOf());
            if (!ctx) return false;

            const DXGI_FORMAT copyFmt = ResolveCopyFormat(desc.Format);
            ID3D11Texture2D* copySrc = srcTex;

            if (desc.SampleDesc.Count > 1u)
            {
                if (!resolveTex_ || poolDevice_.Get() != device.Get() ||
                    resolveW_ != desc.Width || resolveH_ != desc.Height || resolveFmt_ != copyFmt)
                {
                    resolveTex_.Reset();
                    D3D11_TEXTURE2D_DESC rDesc{};
                    rDesc.Width = desc.Width;
                    rDesc.Height = desc.Height;
                    rDesc.MipLevels = 1;
                    rDesc.ArraySize = 1;
                    rDesc.Format = copyFmt;
                    rDesc.SampleDesc.Count = 1;
                    rDesc.Usage = D3D11_USAGE_DEFAULT;
                    if (FAILED(device->CreateTexture2D(&rDesc, nullptr, resolveTex_.GetAddressOf())))
                        return false;
                    resolveW_ = desc.Width;
                    resolveH_ = desc.Height;
                    resolveFmt_ = copyFmt;
                }
                ctx->ResolveSubresource(resolveTex_.Get(), 0, srcTex, 0, copyFmt);
                copySrc = resolveTex_.Get();
            }

            if (!stagingTex_ || poolDevice_.Get() != device.Get() ||
                stagingW_ != desc.Width || stagingH_ != desc.Height || stagingFmt_ != copyFmt)
            {
                stagingTex_.Reset();
                if (poolDevice_.Get() != device.Get()) resolveTex_.Reset();
                poolDevice_ = device;
                D3D11_TEXTURE2D_DESC sDesc{};
                sDesc.Width = desc.Width;
                sDesc.Height = desc.Height;
                sDesc.MipLevels = 1;
                sDesc.ArraySize = 1;
                sDesc.Format = copyFmt;
                sDesc.SampleDesc.Count = 1;
                sDesc.Usage = D3D11_USAGE_STAGING;
                sDesc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
                if (FAILED(device->CreateTexture2D(&sDesc, nullptr, stagingTex_.GetAddressOf())))
                {
                    ReleasePoolLocked();
                    return false;
                }
                stagingW_ = desc.Width;
                stagingH_ = desc.Height;
                stagingFmt_ = copyFmt;
            }

            ctx->CopySubresourceRegion(stagingTex_.Get(), 0, 0, 0, 0, copySrc, 0, nullptr);

            D3D11_MAPPED_SUBRESOURCE mapped{};
            if (FAILED(ctx->Map(stagingTex_.Get(), 0, D3D11_MAP_READ, 0, &mapped)) || !mapped.pData)
                return false;

            const uint64_t frameSeq = frameSeq_.fetch_add(1, std::memory_order_relaxed) + 1u;
            const bool ok = ConvertAndPublishLocked(
                desc.Width, desc.Height, copyFmt,
                static_cast<const uint8_t*>(mapped.pData), mapped.RowPitch, frameSeq);
            ctx->Unmap(stagingTex_.Get(), 0);
            return ok;
        }

        bool ConvertAndPublishLocked(uint32_t srcW, uint32_t srcH, DXGI_FORMAT fmt,
                                     const uint8_t* srcBase, size_t srcRowPitch, uint64_t unityFrame)
        {
            if (!UnpackDxgiToBgr24(fmt, srcW, srcH, srcBase, srcRowPitch, scratchBgr_))
            {
                failed_ = true;
                armed_ = false;
                captureArmed_.store(false, std::memory_order_release);
                error_ = "Failed to unpack swapchain pixels";
                return false;
            }

            uint32_t dstW = srcW;
            uint32_t dstH = srcH;
            ComputeTargetSize(srcW, srcH, reqW_, reqH_, dstW, dstH);

            if (dstW == srcW && dstH == srcH)
            {
                capturedBgr_ = std::move(scratchBgr_);
            }
            else
            {
                if (!ResizeBgr24(scratchBgr_.data(), srcW, srcH, dstW, dstH, capturedBgr_))
                {
                    failed_ = true;
                    armed_ = false;
                    captureArmed_.store(false, std::memory_order_release);
                    error_ = "Failed to resize captured frame";
                    return false;
                }
            }

            capturedW_ = dstW;
            capturedH_ = dstH;
            capturedUnityFrame_ = unityFrame;
            ready_ = true;
            failed_ = false;
            armed_ = false;
            captureArmed_.store(false, std::memory_order_release);
            return true;
        }

        void ReleasePoolLocked()
        {
            stagingTex_.Reset();
            resolveTex_.Reset();
            poolDevice_.Reset();
            stagingW_ = stagingH_ = 0;
            stagingFmt_ = DXGI_FORMAT_UNKNOWN;
            resolveW_ = resolveH_ = 0;
            resolveFmt_ = DXGI_FORMAT_UNKNOWN;
        }

        inline static std::atomic<PresentCapture*> s_instance_{nullptr};
        inline static std::atomic<PresentFn> s_origPresent_{nullptr};

        std::mutex hookMutex_;
        GakuHookService hooks_{};
        WindowFinderFn findWindow_;
        void* presentTarget_{nullptr};
        std::atomic<bool> hookInstalled_{false};
        std::atomic<bool> shuttingDown_{false};
        std::atomic<bool> captureArmed_{false};
        std::atomic<uint64_t> frameSeq_{0};

        std::mutex captureOpMutex_;
        std::mutex presentMutex_;
        std::condition_variable cv_;

        Microsoft::WRL::ComPtr<ID3D11Device> poolDevice_;
        Microsoft::WRL::ComPtr<ID3D11Texture2D> stagingTex_;
        Microsoft::WRL::ComPtr<ID3D11Texture2D> resolveTex_;
        uint32_t stagingW_{0}, stagingH_{0};
        DXGI_FORMAT stagingFmt_{DXGI_FORMAT_UNKNOWN};
        uint32_t resolveW_{0}, resolveH_{0};
        DXGI_FORMAT resolveFmt_{DXGI_FORMAT_UNKNOWN};

        std::vector<uint8_t> scratchBgr_;
        std::vector<uint8_t> capturedBgr_;
        uint32_t reqW_{0}, reqH_{0};
        uint32_t capturedW_{0}, capturedH_{0};
        uint64_t capturedUnityFrame_{0};
        bool armed_{false};
        bool ready_{false};
        bool failed_{false};
        std::string error_;
    };
}
