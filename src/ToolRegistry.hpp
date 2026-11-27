#pragma once

#include "../include/GakuPlugin.h"
#include "../include/GakuAutoToolsRegistry.h"
#include "GkJsonLite.hpp"
#include "JsonWriter.hpp"
#include "MainThread.hpp"

#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <optional>
#include <string>
#include <utility>
#include <vector>

namespace GakuAutoTools
{
    inline void AppendJsonLiteValue(const GakuMotion::jsonlite::Value& val, Json::Builder& j)
    {
        using T = GakuMotion::jsonlite::Type;
        switch (val.type)
        {
        case T::Null:
            j.Null();
            break;
        case T::Bool:
            j.Bool(val.boolValue);
            break;
        case T::Number:
        {
            const double d = val.numberValue;
            if (!std::isfinite(d))
            {
                j.Null();
            }
            else if (d == std::floor(d) && d >= -9007199254740992.0 && d <= 9007199254740992.0)
            {
                j.Int(static_cast<int64_t>(d));
            }
            else
            {
                char buf[64]{};
                std::snprintf(buf, sizeof(buf), "%.15g", d);
                std::string s(buf);
                if (s == "-0") s = "0";
                j.Raw(s);
            }
            break;
        }
        case T::String:
            j.String(val.stringValue);
            break;
        case T::Array:
            j.BeginArray();
            for (const auto& item : val.arrayItems)
                AppendJsonLiteValue(item, j);
            j.EndArray();
            break;
        case T::Object:
            j.BeginObject();
            for (const auto& kv : val.objectMembers)
            {
                j.Key(kv.first);
                AppendJsonLiteValue(kv.second, j);
            }
            j.EndObject();
            break;
        }
    }

    inline std::string SerializeJsonLiteValue(const GakuMotion::jsonlite::Value& val)
    {
        Json::Builder j;
        AppendJsonLiteValue(val, j);
        return j.Take();
    }

    class ToolRegistry
    {
    public:
        static constexpr uint32_t kInitialResponseBytes = 16u * 1024u;
        static constexpr uint32_t kMaxResponseBytes = 4u * 1024u * 1024u;
        static constexpr size_t kMaxFrameBytes = 64u * 1024u * 1024u;
        static constexpr uint32_t kMainThreadTimeoutMs = 10000u;

        struct ToolEntry
        {
            std::string ownerPluginId;
            std::string name;
            std::string description;
            std::string inputSchemaJson;
            uint32_t executionThread{GAKU_AUTOTOOLS_THREAD_ANY};
            GakuAutoToolsInvokeFn invoke{nullptr};
            void* userData{nullptr};
        };

        struct FrameProviderEntry
        {
            std::string ownerPluginId;
            GakuAutoToolsCaptureFrameFn captureBgr24{nullptr};
            void* userData{nullptr};
        };

        void Initialize(const GakuMainThreadService* mainThread)
        {
            if (mainThread) mainThread_ = *mainThread;
            else mainThread_ = {};
            shuttingDown_.store(false, std::memory_order_release);
        }

        void BeginShutdown() noexcept
        {
            shuttingDown_.store(true, std::memory_order_release);
        }

        GakuAutoToolsRegistryV1 BuildServiceTable() noexcept
        {
            GakuAutoToolsRegistryV1 tbl{};
            tbl.abiVersion = GAKU_AUTOTOOLS_REGISTRY_VERSION;
            tbl.structSize = sizeof(GakuAutoToolsRegistryV1);
            tbl.context = this;
            tbl.registerTool = &ApiRegisterTool;
            tbl.unregisterTool = &ApiUnregisterTool;
            tbl.unregisterOwner = &ApiUnregisterOwner;
            tbl.registerFrameProvider = &ApiRegisterFrameProvider;
            tbl.unregisterFrameProvider = &ApiUnregisterFrameProvider;
            return tbl;
        }

        GakuStatus RegisterTool(const GakuAutoToolsToolDescV1* desc)
        {
            if (!desc) return GAKU_E_INVALID_ARGUMENT;
            if (desc->abiVersion != GAKU_AUTOTOOLS_REGISTRY_VERSION) return GAKU_E_VERSION;
            if (desc->structSize < sizeof(GakuAutoToolsToolDescV1)) return GAKU_E_SIZE;
            if (!desc->ownerPluginId || !desc->ownerPluginId[0]) return GAKU_E_INVALID_ARGUMENT;
            if (!desc->name || !desc->name[0]) return GAKU_E_INVALID_ARGUMENT;
            if (!desc->invoke) return GAKU_E_INVALID_ARGUMENT;
            if (desc->executionThread != GAKU_AUTOTOOLS_THREAD_ANY &&
                desc->executionThread != GAKU_AUTOTOOLS_THREAD_MAIN)
            {
                return GAKU_E_INVALID_ARGUMENT;
            }
            if (shuttingDown_.load(std::memory_order_acquire))
                return GAKU_E_SHUTTING_DOWN;

            std::string schema = "{}";
            if (desc->inputSchemaJson && desc->inputSchemaJson[0])
            {
                GakuMotion::jsonlite::Value parsed;
                std::string err;
                if (!GakuMotion::jsonlite::ParseText(desc->inputSchemaJson, parsed, err) || !parsed.IsObject())
                    return GAKU_E_INVALID_ARGUMENT;
                schema = SerializeJsonLiteValue(parsed);
            }

            ToolEntry entry;
            entry.ownerPluginId = desc->ownerPluginId;
            entry.name = desc->name;
            entry.description = desc->description ? desc->description : "";
            entry.inputSchemaJson = std::move(schema);
            entry.executionThread = desc->executionThread;
            entry.invoke = desc->invoke;
            entry.userData = desc->userData;

            std::lock_guard<std::mutex> lock(mutex_);
            for (auto& existing : tools_)
            {
                if (existing.name == entry.name)
                {
                    if (existing.ownerPluginId != entry.ownerPluginId)
                        return GAKU_E_CONFLICT;
                    existing = std::move(entry);
                    return GAKU_OK;
                }
            }
            tools_.push_back(std::move(entry));
            return GAKU_OK;
        }

        GakuStatus UnregisterTool(const char* name)
        {
            if (!name || !name[0]) return GAKU_E_INVALID_ARGUMENT;
            std::lock_guard<std::mutex> lock(mutex_);
            for (auto it = tools_.begin(); it != tools_.end(); ++it)
            {
                if (it->name == name)
                {
                    tools_.erase(it);
                    return GAKU_OK;
                }
            }
            return GAKU_E_UNAVAILABLE;
        }

        GakuStatus UnregisterOwner(const char* ownerPluginId)
        {
            if (!ownerPluginId || !ownerPluginId[0]) return GAKU_E_INVALID_ARGUMENT;
            std::lock_guard<std::mutex> lock(mutex_);
            for (auto it = tools_.begin(); it != tools_.end();)
            {
                if (it->ownerPluginId == ownerPluginId)
                    it = tools_.erase(it);
                else
                    ++it;
            }
            if (frameProvider_ && frameProvider_->ownerPluginId == ownerPluginId)
                frameProvider_.reset();
            return GAKU_OK;
        }

        GakuStatus RegisterFrameProvider(const GakuAutoToolsFrameProviderV1* provider)
        {
            if (!provider) return GAKU_E_INVALID_ARGUMENT;
            if (provider->abiVersion != GAKU_AUTOTOOLS_REGISTRY_VERSION) return GAKU_E_VERSION;
            if (provider->structSize < sizeof(GakuAutoToolsFrameProviderV1)) return GAKU_E_SIZE;
            if (!provider->ownerPluginId || !provider->ownerPluginId[0]) return GAKU_E_INVALID_ARGUMENT;
            if (!provider->captureBgr24) return GAKU_E_INVALID_ARGUMENT;
            if (shuttingDown_.load(std::memory_order_acquire))
                return GAKU_E_SHUTTING_DOWN;

            FrameProviderEntry entry;
            entry.ownerPluginId = provider->ownerPluginId;
            entry.captureBgr24 = provider->captureBgr24;
            entry.userData = provider->userData;

            std::lock_guard<std::mutex> lock(mutex_);
            if (frameProvider_ && frameProvider_->ownerPluginId != entry.ownerPluginId)
                return GAKU_E_CONFLICT;
            frameProvider_ = std::move(entry);
            return GAKU_OK;
        }

        GakuStatus UnregisterFrameProvider(const char* ownerPluginId)
        {
            if (!ownerPluginId || !ownerPluginId[0]) return GAKU_E_INVALID_ARGUMENT;
            std::lock_guard<std::mutex> lock(mutex_);
            if (frameProvider_ && frameProvider_->ownerPluginId == ownerPluginId)
            {
                frameProvider_.reset();
                return GAKU_OK;
            }
            return GAKU_E_UNAVAILABLE;
        }

        size_t ToolCount() const
        {
            std::lock_guard<std::mutex> lock(mutex_);
            return tools_.size();
        }

        bool HasFrameProvider() const
        {
            std::lock_guard<std::mutex> lock(mutex_);
            return frameProvider_.has_value();
        }

        std::string FrameProviderOwner() const
        {
            std::lock_guard<std::mutex> lock(mutex_);
            return frameProvider_ ? frameProvider_->ownerPluginId : std::string{};
        }

        std::string BuildToolsJson() const
        {
            std::vector<ToolEntry> snapshot;
            {
                std::lock_guard<std::mutex> lock(mutex_);
                snapshot = tools_;
            }

            Json::Builder j;
            j.BeginObject();
            j.KvBool("ok", true);
            j.Key("tools");
            j.BeginArray();
            for (const auto& t : snapshot)
            {
                j.BeginObject();
                j.KvString("owner", t.ownerPluginId);
                j.KvString("name", t.name);
                j.KvString("description", t.description);
                j.Key("inputSchema");
                j.Raw(t.inputSchemaJson.empty() ? "{}" : t.inputSchemaJson);
                j.KvString("executionThread",
                    t.executionThread == GAKU_AUTOTOOLS_THREAD_MAIN ? "main" : "any");
                j.EndObject();
            }
            j.EndArray();
            j.EndObject();
            return j.Take();
        }

        bool InvokeTool(const std::string& name, const std::string& argsJson,
                        int& outHttpStatus, std::string& outResponseJson) const
        {
            if (shuttingDown_.load(std::memory_order_acquire))
            {
                outHttpStatus = 503;
                outResponseJson = MakeErrJson("Plugin is shutting down");
                return false;
            }

            ToolEntry tool;
            bool found = false;
            {
                std::lock_guard<std::mutex> lock(mutex_);
                for (const auto& t : tools_)
                {
                    if (t.name == name)
                    {
                        tool = t;
                        found = true;
                        break;
                    }
                }
            }
            if (!found || !tool.invoke)
            {
                outHttpStatus = 404;
                outResponseJson = MakeErrJson("Unknown tool: " + name);
                return false;
            }

            struct InvokeCtx
            {
                ToolEntry tool;
                std::string argsJson;
                GakuStatus status{GAKU_E_INTERNAL};
                std::string rawResp;
                std::string err;
            };
            auto ctx = std::make_shared<InvokeCtx>();
            ctx->tool = std::move(tool);
            ctx->argsJson = argsJson.empty() ? std::string("{}") : argsJson;

            auto runInvoke = [ctx]() {
                std::vector<char> buf(kInitialResponseBytes, '\0');
                for (int attempt = 0; attempt < 8; ++attempt)
                {
                    uint32_t required = 0;
                    const GakuStatus st = ctx->tool.invoke(
                        ctx->tool.userData,
                        ctx->argsJson.c_str(),
                        static_cast<uint32_t>(buf.size()),
                        buf.data(),
                        &required);
                    if (st == GAKU_OK)
                    {
                        buf.back() = '\0';
                        ctx->rawResp = buf.data();
                        if (ctx->rawResp.empty()) ctx->rawResp = "{}";
                        ctx->status = GAKU_OK;
                        return;
                    }
                    if (st == GAKU_E_SIZE)
                    {
                        size_t nextCap = (required > buf.size())
                            ? static_cast<size_t>(required)
                            : (buf.size() * 2u);
                        if (nextCap > kMaxResponseBytes)
                        {
                            ctx->status = GAKU_E_SIZE;
                            ctx->err = "Tool response exceeds 4MB limit";
                            return;
                        }
                        buf.assign(nextCap, '\0');
                        continue;
                    }
                    buf.back() = '\0';
                    ctx->rawResp = buf.data();
                    ctx->status = st;
                    return;
                }
                ctx->status = GAKU_E_SIZE;
                ctx->err = "Tool response buffer retry limit exceeded";
            };

            if (ctx->tool.executionThread == GAKU_AUTOTOOLS_THREAD_MAIN)
            {
                std::string mtErr;
                if (!RunOnMainThread(mainThread_, shuttingDown_, kMainThreadTimeoutMs, runInvoke, mtErr))
                {
                    outHttpStatus = 503;
                    outResponseJson = MakeErrJson(mtErr);
                    return false;
                }
            }
            else
            {
                runInvoke();
            }

            if (ctx->status == GAKU_OK)
            {
                outHttpStatus = 200;
                outResponseJson = std::move(ctx->rawResp);
                return true;
            }

            if (ctx->status == GAKU_E_INVALID_ARGUMENT) outHttpStatus = 400;
            else if (ctx->status == GAKU_E_UNAVAILABLE || ctx->status == GAKU_E_SHUTTING_DOWN) outHttpStatus = 503;
            else outHttpStatus = 500;

            if (!ctx->rawResp.empty())
            {
                GakuMotion::jsonlite::Value parsed;
                std::string parseErr;
                if (GakuMotion::jsonlite::ParseText(ctx->rawResp, parsed, parseErr) && parsed.IsObject())
                {
                    outResponseJson = std::move(ctx->rawResp);
                    return false;
                }
            }

            outResponseJson = MakeErrJson(!ctx->err.empty()
                ? ctx->err
                : ("Tool '" + name + "' failed with status=" + std::to_string(ctx->status)));
            return false;
        }

        bool TryCaptureFrameFromProvider(uint32_t reqW, uint32_t reqH,
                                         std::vector<uint8_t>& outBgr,
                                         uint32_t& outW, uint32_t& outH,
                                         uint64_t& outUnityFrame,
                                         std::string& outOwner,
                                         bool& outHandled,
                                         std::string& outError) const
        {
            outBgr.clear();
            outW = 0;
            outH = 0;
            outUnityFrame = 0;
            outOwner.clear();
            outHandled = false;
            outError.clear();

            std::optional<FrameProviderEntry> provider;
            {
                std::lock_guard<std::mutex> lock(mutex_);
                provider = frameProvider_;
            }
            if (!provider || !provider->captureBgr24)
                return false;

            outHandled = true;
            outOwner = provider->ownerPluginId;

            if (shuttingDown_.load(std::memory_order_acquire))
            {
                outError = "Plugin is shutting down";
                return false;
            }

            size_t initCap = 1920u * 1080u * 3u;
            if (reqW > 0 && reqH > 0)
            {
                const size_t pixels = static_cast<size_t>(reqW) * static_cast<size_t>(reqH);
                if (pixels <= kMaxFrameBytes / 3u)
                    initCap = pixels * 3u;
            }

            std::vector<uint8_t> buf(initCap);
            char errBuf[256]{};
            for (int attempt = 0; attempt < 4; ++attempt)
            {
                uint32_t w = 0, h = 0;
                uint64_t frame = 0;
                size_t required = 0;
                errBuf[0] = '\0';
                const GakuStatus st = provider->captureBgr24(
                    provider->userData,
                    reqW, reqH,
                    &w, &h, &frame,
                    buf.empty() ? nullptr : buf.data(),
                    buf.size(),
                    &required,
                    errBuf, sizeof(errBuf));
                if (st == GAKU_OK)
                {
                    if (w == 0 || h == 0)
                    {
                        outError = "Frame provider returned empty dimensions";
                        return false;
                    }
                    const size_t expected = static_cast<size_t>(w) * static_cast<size_t>(h) * 3u;
                    if (buf.size() < expected)
                    {
                        outError = "Frame provider returned truncated pixel buffer";
                        return false;
                    }
                    buf.resize(expected);
                    outBgr = std::move(buf);
                    outW = w;
                    outH = h;
                    outUnityFrame = frame;
                    return true;
                }
                if (st == GAKU_E_SIZE)
                {
                    if (required == 0 || required > kMaxFrameBytes)
                    {
                        outError = errBuf[0] ? std::string(errBuf) : "Frame provider buffer size invalid or too large";
                        return false;
                    }
                    buf.resize(required);
                    continue;
                }
                outError = errBuf[0]
                    ? std::string(errBuf)
                    : ("Frame provider '" + outOwner + "' failed with status=" + std::to_string(st));
                return false;
            }

            outError = "Frame provider retry limit exceeded";
            return false;
        }

    private:
        static std::string MakeErrJson(const std::string& msg)
        {
            Json::Builder j;
            j.BeginObject();
            j.KvBool("ok", false);
            j.KvString("error", msg);
            j.EndObject();
            return j.Take();
        }

        static GakuStatus ApiRegisterTool(void* context, const GakuAutoToolsToolDescV1* desc)
        {
            auto* self = static_cast<ToolRegistry*>(context);
            return self ? self->RegisterTool(desc) : GAKU_E_INVALID_ARGUMENT;
        }

        static GakuStatus ApiUnregisterTool(void* context, const char* name)
        {
            auto* self = static_cast<ToolRegistry*>(context);
            return self ? self->UnregisterTool(name) : GAKU_E_INVALID_ARGUMENT;
        }

        static GakuStatus ApiUnregisterOwner(void* context, const char* ownerPluginId)
        {
            auto* self = static_cast<ToolRegistry*>(context);
            return self ? self->UnregisterOwner(ownerPluginId) : GAKU_E_INVALID_ARGUMENT;
        }

        static GakuStatus ApiRegisterFrameProvider(void* context, const GakuAutoToolsFrameProviderV1* provider)
        {
            auto* self = static_cast<ToolRegistry*>(context);
            return self ? self->RegisterFrameProvider(provider) : GAKU_E_INVALID_ARGUMENT;
        }

        static GakuStatus ApiUnregisterFrameProvider(void* context, const char* ownerPluginId)
        {
            auto* self = static_cast<ToolRegistry*>(context);
            return self ? self->UnregisterFrameProvider(ownerPluginId) : GAKU_E_INVALID_ARGUMENT;
        }

        GakuMainThreadService mainThread_{};
        std::atomic<bool> shuttingDown_{false};
        mutable std::mutex mutex_;
        std::vector<ToolEntry> tools_;
        std::optional<FrameProviderEntry> frameProvider_;
    };
}
