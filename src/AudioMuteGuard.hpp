// SPDX-License-Identifier: MIT
#pragma once

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif

#include <windows.h>
#include <mmdeviceapi.h>
#include <audiopolicy.h>
#include <tlhelp32.h>

#include <atomic>
#include <cstdint>
#include <mutex>
#include <set>
#include <thread>
#include <vector>

namespace GakuAutoTools
{
    struct AudioMuteSnapshot
    {
        bool initialized{false};
        bool muted{false};
        uint64_t sessionsUpdated{0};
    };

    /**
     * In-process WASAPI per-process audio session mute guard.
     * Pre-creates and mutes the process default session (GUID_NULL) and registers
     * IAudioSessionNotification / IMMNotificationClient on active render endpoints
     * to mute newly created audio sessions from gakumas.exe or its child processes
     * (such as msedgewebview2.exe) without affecting other Windows applications.
     */
    class AudioMuteGuard
    {
    public:
        AudioMuteGuard() = default;
        ~AudioMuteGuard() { Shutdown(); }

        AudioMuteGuard(const AudioMuteGuard&) = delete;
        AudioMuteGuard& operator=(const AudioMuteGuard&) = delete;

        void Initialize(bool muteOnStartup, bool enableOsAudio = true)
        {
            if (initialized_.exchange(true, std::memory_order_acq_rel))
                return;

            enableOsAudio_.store(enableOsAudio, std::memory_order_release);
            muted_.store(muteOnStartup, std::memory_order_release);
            shuttingDown_.store(false, std::memory_order_release);

            if (!enableOsAudio)
                return;

            wakeEvent_ = CreateEventW(nullptr, FALSE, FALSE, nullptr);
            workerThread_ = std::thread([this]() { WorkerLoop(); });
        }

        void Shutdown()
        {
            if (!initialized_.exchange(false, std::memory_order_acq_rel))
                return;

            shuttingDown_.store(true, std::memory_order_release);
            if (wakeEvent_)
                SetEvent(wakeEvent_);
            if (workerThread_.joinable())
                workerThread_.join();
            if (wakeEvent_)
            {
                CloseHandle(wakeEvent_);
                wakeEvent_ = nullptr;
            }
        }

        void SetMuted(bool muted) noexcept
        {
            muted_.store(muted, std::memory_order_release);
            dirty_.store(true, std::memory_order_release);
            if (wakeEvent_)
                SetEvent(wakeEvent_);
        }

        bool IsMuted() const noexcept
        {
            return muted_.load(std::memory_order_acquire);
        }

        AudioMuteSnapshot Snapshot() const noexcept
        {
            AudioMuteSnapshot snap{};
            snap.initialized = initialized_.load(std::memory_order_acquire);
            snap.muted = muted_.load(std::memory_order_acquire);
            snap.sessionsUpdated = sessionsUpdated_.load(std::memory_order_relaxed);
            return snap;
        }

    private:
        class SessionNotifySink final : public IAudioSessionNotification
        {
        public:
            explicit SessionNotifySink(AudioMuteGuard* owner) noexcept : owner_(owner) {}

            ULONG STDMETHODCALLTYPE AddRef() override { return static_cast<ULONG>(++refCount_); }
            ULONG STDMETHODCALLTYPE Release() override
            {
                const LONG c = --refCount_;
                if (c == 0) delete this;
                return static_cast<ULONG>(c);
            }
            HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void** ppv) override
            {
                if (!ppv) return E_POINTER;
                if (riid == __uuidof(IUnknown) || riid == __uuidof(IAudioSessionNotification))
                {
                    *ppv = static_cast<IAudioSessionNotification*>(this);
                    AddRef();
                    return S_OK;
                }
                *ppv = nullptr;
                return E_NOINTERFACE;
            }

            HRESULT STDMETHODCALLTYPE OnSessionCreated(IAudioSessionControl* newSession) override
            {
                if (owner_ && newSession)
                {
                    owner_->ApplyMuteToControl(newSession, owner_->muted_.load(std::memory_order_acquire));
                    owner_->dirty_.store(true, std::memory_order_release);
                    if (owner_->wakeEvent_) SetEvent(owner_->wakeEvent_);
                }
                return S_OK;
            }

        private:
            AudioMuteGuard* owner_;
            std::atomic<LONG> refCount_{1};
        };

        class DeviceNotifySink final : public IMMNotificationClient
        {
        public:
            explicit DeviceNotifySink(AudioMuteGuard* owner) noexcept : owner_(owner) {}

            ULONG STDMETHODCALLTYPE AddRef() override { return static_cast<ULONG>(++refCount_); }
            ULONG STDMETHODCALLTYPE Release() override
            {
                const LONG c = --refCount_;
                if (c == 0) delete this;
                return static_cast<ULONG>(c);
            }
            HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void** ppv) override
            {
                if (!ppv) return E_POINTER;
                if (riid == __uuidof(IUnknown) || riid == __uuidof(IMMNotificationClient))
                {
                    *ppv = static_cast<IMMNotificationClient*>(this);
                    AddRef();
                    return S_OK;
                }
                *ppv = nullptr;
                return E_NOINTERFACE;
            }

            HRESULT STDMETHODCALLTYPE OnDeviceStateChanged(LPCWSTR, DWORD) override { Signal(); return S_OK; }
            HRESULT STDMETHODCALLTYPE OnDeviceAdded(LPCWSTR) override { Signal(); return S_OK; }
            HRESULT STDMETHODCALLTYPE OnDeviceRemoved(LPCWSTR) override { Signal(); return S_OK; }
            HRESULT STDMETHODCALLTYPE OnDefaultDeviceChanged(EDataFlow flow, ERole, LPCWSTR) override
            {
                if (flow == eRender) Signal();
                return S_OK;
            }
            HRESULT STDMETHODCALLTYPE OnPropertyValueChanged(LPCWSTR, const PROPERTYKEY) override { return S_OK; }

        private:
            void Signal() noexcept
            {
                if (owner_)
                {
                    owner_->devicesDirty_.store(true, std::memory_order_release);
                    owner_->dirty_.store(true, std::memory_order_release);
                    if (owner_->wakeEvent_) SetEvent(owner_->wakeEvent_);
                }
            }

            AudioMuteGuard* owner_;
            std::atomic<LONG> refCount_{1};
        };

        struct TrackedSessionManager
        {
            IAudioSessionManager2* manager{nullptr};
            SessionNotifySink* sink{nullptr};
        };

        static std::set<DWORD> CollectOwnedPids() noexcept
        {
            std::set<DWORD> owned;
            const DWORD selfPid = GetCurrentProcessId();
            owned.insert(selfPid);

            HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
            if (snap == INVALID_HANDLE_VALUE)
                return owned;

            PROCESSENTRY32W pe{};
            pe.dwSize = sizeof(pe);
            std::vector<std::pair<DWORD, DWORD>> edges;
            if (Process32FirstW(snap, &pe))
            {
                do
                {
                    edges.emplace_back(pe.th32ProcessID, pe.th32ParentProcessID);
                    pe.dwSize = sizeof(pe);
                } while (Process32NextW(snap, &pe));
            }
            CloseHandle(snap);

            bool grew = true;
            while (grew)
            {
                grew = false;
                for (const auto& [pid, ppid] : edges)
                {
                    if (owned.count(ppid) && !owned.count(pid))
                    {
                        owned.insert(pid);
                        grew = true;
                    }
                }
            }
            return owned;
        }

        void ApplyMuteToControl(IAudioSessionControl* ctrl, bool mute, bool allowZeroPid = false) noexcept
        {
            if (!ctrl) return;
            IAudioSessionControl2* ctrl2 = nullptr;
            if (FAILED(ctrl->QueryInterface(__uuidof(IAudioSessionControl2), reinterpret_cast<void**>(&ctrl2))) || !ctrl2)
                return;

            DWORD sessionPid = 0;
            const HRESULT hrPid = ctrl2->GetProcessId(&sessionPid);
            ctrl2->Release();
            if (FAILED(hrPid))
                return;

            if (sessionPid == 0)
            {
                if (!allowZeroPid) return;
            }
            else
            {
                const std::set<DWORD> ownedPids = CollectOwnedPids();
                if (ownedPids.count(sessionPid) == 0)
                    return;
            }

            ISimpleAudioVolume* vol = nullptr;
            if (SUCCEEDED(ctrl->QueryInterface(__uuidof(ISimpleAudioVolume), reinterpret_cast<void**>(&vol))) && vol)
            {
                BOOL currentMute = FALSE;
                if (FAILED(vol->GetMute(&currentMute)) || currentMute != (mute ? TRUE : FALSE))
                {
                    if (SUCCEEDED(vol->SetMute(mute ? TRUE : FALSE, nullptr)))
                        sessionsUpdated_.fetch_add(1, std::memory_order_relaxed);
                }
                vol->Release();
            }
        }

        void ClearManagers(std::vector<TrackedSessionManager>& managers) noexcept
        {
            for (auto& entry : managers)
            {
                if (entry.manager && entry.sink)
                    entry.manager->UnregisterSessionNotification(entry.sink);
                if (entry.sink) entry.sink->Release();
                if (entry.manager) entry.manager->Release();
            }
            managers.clear();
        }

        void RefreshManagers(IMMDeviceEnumerator* enumerator, std::vector<TrackedSessionManager>& managers) noexcept
        {
            ClearManagers(managers);
            if (!enumerator) return;

            IMMDeviceCollection* col = nullptr;
            if (FAILED(enumerator->EnumAudioEndpoints(eRender, DEVICE_STATE_ACTIVE, &col)) || !col)
                return;

            UINT count = 0;
            if (SUCCEEDED(col->GetCount(&count)))
            {
                for (UINT i = 0; i < count; ++i)
                {
                    IMMDevice* dev = nullptr;
                    if (SUCCEEDED(col->Item(i, &dev)) && dev)
                    {
                        IAudioSessionManager2* mgr = nullptr;
                        if (SUCCEEDED(dev->Activate(__uuidof(IAudioSessionManager2), CLSCTX_ALL, nullptr, reinterpret_cast<void**>(&mgr))) && mgr)
                        {
                            auto* sink = new SessionNotifySink(this);
                            if (FAILED(mgr->RegisterSessionNotification(sink)))
                            {
                                sink->Release();
                                sink = nullptr;
                            }
                            managers.push_back({mgr, sink});
                        }
                        dev->Release();
                    }
                }
            }
            col->Release();
        }

        void ApplyMuteAll(const std::vector<TrackedSessionManager>& managers, bool mute) noexcept
        {
            for (const auto& entry : managers)
            {
                if (!entry.manager) continue;

                // Pre-create / bind default process audio session (GUID_NULL) so both mute-on-startup
                // and normal-startup unmute override any stale per-app mute saved by Windows Audio Policy.
                {
                    IAudioSessionControl* defCtrl = nullptr;
                    if (SUCCEEDED(entry.manager->GetAudioSessionControl(&GUID_NULL, 0, &defCtrl)) && defCtrl)
                    {
                        ApplyMuteToControl(defCtrl, mute, true);
                        defCtrl->Release();
                    }
                }

                IAudioSessionEnumerator* sessEnum = nullptr;
                if (SUCCEEDED(entry.manager->GetSessionEnumerator(&sessEnum)) && sessEnum)
                {
                    int sessCount = 0;
                    if (SUCCEEDED(sessEnum->GetCount(&sessCount)))
                    {
                        for (int i = 0; i < sessCount; ++i)
                        {
                            IAudioSessionControl* ctrl = nullptr;
                            if (SUCCEEDED(sessEnum->GetSession(i, &ctrl)) && ctrl)
                            {
                                ApplyMuteToControl(ctrl, mute);
                                ctrl->Release();
                            }
                        }
                    }
                    sessEnum->Release();
                }
            }
        }

        void WorkerLoop()
        {
            const HRESULT hrCom = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
            const bool comOk = SUCCEEDED(hrCom);

            IMMDeviceEnumerator* enumerator = nullptr;
            DeviceNotifySink* devSink = nullptr;
            std::vector<TrackedSessionManager> managers;

            if (comOk)
            {
                if (SUCCEEDED(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
                                               __uuidof(IMMDeviceEnumerator), reinterpret_cast<void**>(&enumerator))) &&
                    enumerator)
                {
                    devSink = new DeviceNotifySink(this);
                    if (FAILED(enumerator->RegisterEndpointNotificationCallback(devSink)))
                    {
                        devSink->Release();
                        devSink = nullptr;
                    }
                    RefreshManagers(enumerator, managers);
                    ApplyMuteAll(managers, muted_.load(std::memory_order_acquire));
                }
            }

            while (!shuttingDown_.load(std::memory_order_acquire))
            {
                const bool isMuted = muted_.load(std::memory_order_acquire);
                const DWORD waitMs = isMuted ? 1200u : INFINITE;
                if (wakeEvent_)
                    WaitForSingleObject(wakeEvent_, waitMs);
                else
                    Sleep(200);

                if (shuttingDown_.load(std::memory_order_acquire))
                    break;

                if (devicesDirty_.exchange(false, std::memory_order_acq_rel) && enumerator)
                    RefreshManagers(enumerator, managers);

                if (dirty_.exchange(false, std::memory_order_acq_rel) || muted_.load(std::memory_order_acquire))
                    ApplyMuteAll(managers, muted_.load(std::memory_order_acquire));
            }

            ClearManagers(managers);
            if (enumerator && devSink)
                enumerator->UnregisterEndpointNotificationCallback(devSink);
            if (devSink) devSink->Release();
            if (enumerator) enumerator->Release();

            if (comOk)
                CoUninitialize();
        }

        std::atomic<bool> initialized_{false};
        std::atomic<bool> shuttingDown_{false};
        std::atomic<bool> enableOsAudio_{true};
        std::atomic<bool> muted_{false};
        std::atomic<bool> dirty_{false};
        std::atomic<bool> devicesDirty_{false};
        std::atomic<uint64_t> sessionsUpdated_{0};

        HANDLE wakeEvent_{nullptr};
        std::thread workerThread_;
    };
}
