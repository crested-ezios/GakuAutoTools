#pragma once

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif

#include <windows.h>
#include "GkJsonLite.hpp"

#include <algorithm>
#include <cctype>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>

namespace GakuAutoTools
{
    struct AutoToolsConfig
    {
        std::string host{"127.0.0.1"};
        uint16_t port{17170};
        std::string token;
        bool enableVirtualInput{true};
        bool enableUiProbe{true};
        bool keepBottomOnStartup{false};
        bool muteOnStartup{false};
    };

    inline bool ParseEnvBool(const std::string& raw, bool& outValue)
    {
        std::string lower;
        lower.reserve(raw.size());
        for (unsigned char ch : raw)
        {
            if (!std::isspace(ch))
                lower.push_back(static_cast<char>(std::tolower(ch)));
        }
        if (lower == "1" || lower == "true" || lower == "yes" || lower == "on")
        {
            outValue = true;
            return true;
        }
        if (lower == "0" || lower == "false" || lower == "no" || lower == "off")
        {
            outValue = false;
            return true;
        }
        return false;
    }

    inline std::string ReadEnvUtf8(const wchar_t* name)
    {
        wchar_t buf[1024]{};
        const DWORD len = GetEnvironmentVariableW(name, buf, static_cast<DWORD>(std::size(buf)));
        if (len == 0 || len >= std::size(buf)) return {};
        const int utf8Len = WideCharToMultiByte(CP_UTF8, 0, buf, static_cast<int>(len), nullptr, 0, nullptr, nullptr);
        if (utf8Len <= 0) return {};
        std::string out(static_cast<size_t>(utf8Len), '\0');
        WideCharToMultiByte(CP_UTF8, 0, buf, static_cast<int>(len), out.data(), utf8Len, nullptr, nullptr);
        return out;
    }

    inline AutoToolsConfig LoadConfig(const std::filesystem::path& configRoot, std::string& outNote)
    {
        AutoToolsConfig cfg;
        outNote.clear();

        if (!configRoot.empty())
        {
            const std::filesystem::path configPath = configRoot / L"config.json";
            std::error_code ec;
            if (std::filesystem::is_regular_file(configPath, ec))
            {
                std::ifstream file(configPath, std::ios::binary);
                if (file.is_open())
                {
                    std::ostringstream ss;
                    ss << file.rdbuf();
                    const std::string text = ss.str();
                    if (!text.empty())
                    {
                        GakuMotion::jsonlite::Value root;
                        std::string err;
                        if (GakuMotion::jsonlite::ParseText(text, root, err))
                        {
                            const std::string cfgHost = root.StringPath("host", cfg.host);
                            if (cfgHost == "127.0.0.1" || cfgHost == "localhost")
                                cfg.host = "127.0.0.1";
                            const int cfgPort = root.IntPath("port", static_cast<int>(cfg.port));
                            if (cfgPort > 0 && cfgPort <= 65535)
                                cfg.port = static_cast<uint16_t>(cfgPort);
                            cfg.token = root.StringPath("token", cfg.token);
                            cfg.enableVirtualInput = root.BoolPath("enableVirtualInput", cfg.enableVirtualInput);
                            cfg.enableUiProbe = root.BoolPath("enableUiProbe", cfg.enableUiProbe);
                            cfg.keepBottomOnStartup = root.BoolPath("keepBottomOnStartup", cfg.keepBottomOnStartup);
                            cfg.muteOnStartup = root.BoolPath("muteOnStartup", cfg.muteOnStartup);
                        }
                        else
                        {
                            outNote = "config.json parse error: " + err;
                        }
                    }
                }
            }
        }

        const std::string envPort = ReadEnvUtf8(L"GAKU_AUTOTOOLS_PORT");
        if (!envPort.empty())
        {
            char* end = nullptr;
            const long parsed = std::strtol(envPort.c_str(), &end, 10);
            if (end != envPort.c_str() && *end == '\0' && parsed > 0 && parsed <= 65535)
                cfg.port = static_cast<uint16_t>(parsed);
        }

        const std::string envToken = ReadEnvUtf8(L"GAKU_AUTOTOOLS_TOKEN");
        if (!envToken.empty())
            cfg.token = envToken;

        bool parsedBool = false;
        const std::string envKeepBottom = ReadEnvUtf8(L"GAKU_AUTOTOOLS_KEEP_BOTTOM");
        if (!envKeepBottom.empty() && ParseEnvBool(envKeepBottom, parsedBool))
            cfg.keepBottomOnStartup = parsedBool;

        const std::string envMute = ReadEnvUtf8(L"GAKU_AUTOTOOLS_MUTE");
        if (!envMute.empty() && ParseEnvBool(envMute, parsedBool))
            cfg.muteOnStartup = parsedBool;

        // Enforce loopback-only binding for safety.
        cfg.host = "127.0.0.1";
        return cfg;
    }
}
