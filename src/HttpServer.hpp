#pragma once

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif

#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>

#include "JsonWriter.hpp"

#include <atomic>
#include <cctype>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <string>
#include <thread>
#include <utility>
#include <vector>

namespace GakuAutoTools
{
    struct HttpRequest
    {
        std::string method;
        std::string path;
        std::string query;
        std::string body;
        std::string tokenHeader;
    };

    struct HttpResponse
    {
        int statusCode{200};
        std::string contentType{"application/json; charset=utf-8"};
        std::string body;
        std::vector<std::pair<std::string, std::string>> extraHeaders;

        static HttpResponse Json(int code, std::string jsonBody)
        {
            HttpResponse r;
            r.statusCode = code;
            r.contentType = "application/json; charset=utf-8";
            r.body = std::move(jsonBody);
            return r;
        }

        static HttpResponse Binary(int code, std::string bytes,
                                   std::vector<std::pair<std::string, std::string>> headers = {})
        {
            HttpResponse r;
            r.statusCode = code;
            r.contentType = "application/octet-stream";
            r.body = std::move(bytes);
            r.extraHeaders = std::move(headers);
            return r;
        }
    };

    inline std::string UrlDecode(const std::string& in)
    {
        std::string out;
        out.reserve(in.size());
        for (size_t i = 0; i < in.size(); ++i)
        {
            if (in[i] == '+')
            {
                out.push_back(' ');
            }
            else if (in[i] == '%' && i + 2 < in.size() &&
                     std::isxdigit(static_cast<unsigned char>(in[i + 1])) &&
                     std::isxdigit(static_cast<unsigned char>(in[i + 2])))
            {
                const char hex[3]{in[i + 1], in[i + 2], '\0'};
                out.push_back(static_cast<char>(std::strtol(hex, nullptr, 16)));
                i += 2;
            }
            else
            {
                out.push_back(in[i]);
            }
        }
        return out;
    }

    inline std::string QueryParam(const std::string& query, const std::string& key, const std::string& fallback = {})
    {
        size_t pos = 0;
        while (pos < query.size())
        {
            const size_t amp = query.find('&', pos);
            const std::string pair = (amp == std::string::npos) ? query.substr(pos) : query.substr(pos, amp - pos);
            const size_t eq = pair.find('=');
            const std::string k = UrlDecode(eq == std::string::npos ? pair : pair.substr(0, eq));
            if (k == key)
                return eq == std::string::npos ? std::string{} : UrlDecode(pair.substr(eq + 1));
            if (amp == std::string::npos) break;
            pos = amp + 1;
        }
        return fallback;
    }

    class HttpServer
    {
    public:
        using HandlerFn = std::function<HttpResponse(const HttpRequest&)>;

        HttpServer() = default;
        ~HttpServer() { Stop(); }

        HttpServer(const HttpServer&) = delete;
        HttpServer& operator=(const HttpServer&) = delete;

        bool Start(const std::string& host, uint16_t port, std::string requiredToken,
                   HandlerFn handler, std::string& outError)
        {
            Stop();
            outError.clear();
            requiredToken_ = std::move(requiredToken);
            handler_ = std::move(handler);

            WSADATA wsa{};
            if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0)
            {
                outError = "WSAStartup failed";
                return false;
            }
            wsaStarted_ = true;

            SOCKET sock = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
            if (sock == INVALID_SOCKET)
            {
                outError = "socket() failed err=" + std::to_string(WSAGetLastError());
                WSACleanup();
                wsaStarted_ = false;
                return false;
            }

            const BOOL excl = TRUE;
            setsockopt(sock, SOL_SOCKET, SO_EXCLUSIVEADDRUSE, reinterpret_cast<const char*>(&excl), sizeof(excl));

            sockaddr_in addr{};
            addr.sin_family = AF_INET;
            addr.sin_port = htons(port);
            const char* bindIp = (host == "127.0.0.1" || host == "localhost" || host.empty()) ? "127.0.0.1" : "127.0.0.1";
            if (inet_pton(AF_INET, bindIp, &addr.sin_addr) != 1)
            {
                closesocket(sock);
                WSACleanup();
                wsaStarted_ = false;
                outError = "inet_pton failed";
                return false;
            }

            if (bind(sock, reinterpret_cast<const sockaddr*>(&addr), sizeof(addr)) == SOCKET_ERROR)
            {
                outError = "bind(127.0.0.1:" + std::to_string(port) + ") failed err=" + std::to_string(WSAGetLastError());
                closesocket(sock);
                WSACleanup();
                wsaStarted_ = false;
                return false;
            }

            sockaddr_in bound{};
            int boundLen = sizeof(bound);
            if (getsockname(sock, reinterpret_cast<sockaddr*>(&bound), &boundLen) == 0)
                boundPort_.store(ntohs(bound.sin_port), std::memory_order_release);
            else
                boundPort_.store(port, std::memory_order_release);

            if (listen(sock, 16) == SOCKET_ERROR)
            {
                outError = "listen() failed err=" + std::to_string(WSAGetLastError());
                closesocket(sock);
                WSACleanup();
                wsaStarted_ = false;
                return false;
            }

            listenSock_.store(sock, std::memory_order_release);
            stopping_.store(false, std::memory_order_release);
            thread_ = std::thread([this]() { ServeLoop(); });
            return true;
        }

        void Stop()
        {
            stopping_.store(true, std::memory_order_release);
            const SOCKET s = listenSock_.exchange(INVALID_SOCKET, std::memory_order_acq_rel);
            if (s != INVALID_SOCKET)
                closesocket(s);
            if (thread_.joinable())
                thread_.join();
            boundPort_.store(0, std::memory_order_release);
            if (wsaStarted_)
            {
                WSACleanup();
                wsaStarted_ = false;
            }
        }

        uint16_t BoundPort() const noexcept
        {
            return boundPort_.load(std::memory_order_acquire);
        }

    private:
        static bool IEquals(const std::string& a, const char* b)
        {
            const size_t n = std::strlen(b);
            if (a.size() != n) return false;
            for (size_t i = 0; i < n; ++i)
            {
                if (std::tolower(static_cast<unsigned char>(a[i])) !=
                    std::tolower(static_cast<unsigned char>(b[i])))
                    return false;
            }
            return true;
        }

        static std::string Trim(const std::string& s)
        {
            size_t b = 0;
            while (b < s.size() && (s[b] == ' ' || s[b] == '\t' || s[b] == '\r' || s[b] == '\n')) ++b;
            size_t e = s.size();
            while (e > b && (s[e - 1] == ' ' || s[e - 1] == '\t' || s[e - 1] == '\r' || s[e - 1] == '\n')) --e;
            return s.substr(b, e - b);
        }

        static const char* ReasonPhrase(int code) noexcept
        {
            switch (code)
            {
            case 200: return "OK";
            case 400: return "Bad Request";
            case 401: return "Unauthorized";
            case 404: return "Not Found";
            case 405: return "Method Not Allowed";
            case 500: return "Internal Server Error";
            case 503: return "Service Unavailable";
            }
            return "OK";
        }

        static bool SendAll(SOCKET s, const char* data, size_t len)
        {
            size_t sentTotal = 0;
            while (sentTotal < len)
            {
                const int chunk = static_cast<int>((std::min)(len - sentTotal, size_t{1u << 20}));
                const int n = send(s, data + sentTotal, chunk, 0);
                if (n <= 0) return false;
                sentTotal += static_cast<size_t>(n);
            }
            return true;
        }

        void ServeLoop()
        {
            while (!stopping_.load(std::memory_order_acquire))
            {
                const SOCKET ls = listenSock_.load(std::memory_order_acquire);
                if (ls == INVALID_SOCKET) break;

                fd_set readSet;
                FD_ZERO(&readSet);
                FD_SET(ls, &readSet);
                timeval tv{};
                tv.tv_sec = 0;
                tv.tv_usec = 50000;

                const int sel = select(0, &readSet, nullptr, nullptr, &tv);
                if (sel <= 0) continue;
                if (stopping_.load(std::memory_order_acquire)) break;

                SOCKET client = accept(ls, nullptr, nullptr);
                if (client == INVALID_SOCKET) continue;
                HandleClient(client);
                closesocket(client);
            }
        }

        void HandleClient(SOCKET client)
        {
            const DWORD rcvTimeout = 3000;
            setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, reinterpret_cast<const char*>(&rcvTimeout), sizeof(rcvTimeout));
            const DWORD sndTimeout = 5000;
            setsockopt(client, SOL_SOCKET, SO_SNDTIMEO, reinterpret_cast<const char*>(&sndTimeout), sizeof(sndTimeout));

            std::string raw;
            raw.reserve(2048);
            char buf[4096];
            size_t headerEnd = std::string::npos;
            while (raw.size() < 65536)
            {
                const int n = recv(client, buf, sizeof(buf), 0);
                if (n <= 0) return;
                raw.append(buf, static_cast<size_t>(n));
                headerEnd = raw.find("\r\n\r\n");
                if (headerEnd != std::string::npos) break;
            }
            if (headerEnd == std::string::npos)
            {
                SendResponse(client, HttpResponse::Json(400, R"({"ok":false,"error":"malformed headers"})"));
                return;
            }

            const std::string headerBlock = raw.substr(0, headerEnd);
            std::string body = raw.substr(headerEnd + 4);

            size_t lineEnd = headerBlock.find("\r\n");
            const std::string reqLine = (lineEnd == std::string::npos) ? headerBlock : headerBlock.substr(0, lineEnd);
            const size_t sp1 = reqLine.find(' ');
            const size_t sp2 = (sp1 == std::string::npos) ? std::string::npos : reqLine.find(' ', sp1 + 1);
            if (sp1 == std::string::npos || sp2 == std::string::npos)
            {
                SendResponse(client, HttpResponse::Json(400, R"({"ok":false,"error":"malformed request line"})"));
                return;
            }

            HttpRequest req;
            req.method = reqLine.substr(0, sp1);
            const std::string target = reqLine.substr(sp1 + 1, sp2 - sp1 - 1);
            const size_t qPos = target.find('?');
            req.path = (qPos == std::string::npos) ? target : target.substr(0, qPos);
            req.query = (qPos == std::string::npos) ? std::string{} : target.substr(qPos + 1);

            size_t contentLength = 0;
            if (lineEnd != std::string::npos)
            {
                size_t pos = lineEnd + 2;
                while (pos < headerBlock.size())
                {
                    size_t next = headerBlock.find("\r\n", pos);
                    const std::string line = (next == std::string::npos)
                        ? headerBlock.substr(pos)
                        : headerBlock.substr(pos, next - pos);
                    const size_t colon = line.find(':');
                    if (colon != std::string::npos)
                    {
                        const std::string k = Trim(line.substr(0, colon));
                        const std::string v = Trim(line.substr(colon + 1));
                        if (IEquals(k, "Content-Length"))
                            contentLength = static_cast<size_t>(std::strtoull(v.c_str(), nullptr, 10));
                        else if (IEquals(k, "X-Gaku-Token"))
                            req.tokenHeader = v;
                    }
                    if (next == std::string::npos) break;
                    pos = next + 2;
                }
            }

            if (contentLength > 4u * 1024u * 1024u)
            {
                SendResponse(client, HttpResponse::Json(400, R"({"ok":false,"error":"body too large"})"));
                return;
            }
            while (body.size() < contentLength)
            {
                const int n = recv(client, buf, sizeof(buf), 0);
                if (n <= 0) return;
                body.append(buf, static_cast<size_t>(n));
            }
            if (body.size() > contentLength) body.resize(contentLength);
            req.body = std::move(body);

            if (!requiredToken_.empty() && req.tokenHeader != requiredToken_)
            {
                SendResponse(client, HttpResponse::Json(401, R"({"ok":false,"error":"unauthorized"})"));
                return;
            }

            HttpResponse resp;
            if (handler_)
            {
                try
                {
                    resp = handler_(req);
                }
                catch (...)
                {
                    resp = HttpResponse::Json(500, R"({"ok":false,"error":"internal handler exception"})");
                }
            }
            else
            {
                resp = HttpResponse::Json(503, R"({"ok":false,"error":"no handler"})");
            }
            SendResponse(client, resp);
        }

        static void SendResponse(SOCKET client, const HttpResponse& resp)
        {
            std::string head;
            head.reserve(256);
            head += "HTTP/1.1 " + std::to_string(resp.statusCode) + " " + ReasonPhrase(resp.statusCode) + "\r\n";
            head += "Content-Type: " + resp.contentType + "\r\n";
            head += "Content-Length: " + std::to_string(resp.body.size()) + "\r\n";
            head += "Connection: close\r\n";
            for (const auto& kv : resp.extraHeaders)
            {
                head += kv.first + ": " + kv.second + "\r\n";
            }
            head += "\r\n";
            if (!SendAll(client, head.data(), head.size())) return;
            if (!resp.body.empty()) SendAll(client, resp.body.data(), resp.body.size());
        }

        std::atomic<SOCKET> listenSock_{INVALID_SOCKET};
        std::atomic<bool> stopping_{false};
        std::atomic<uint16_t> boundPort_{0};
        bool wsaStarted_{false};
        std::string requiredToken_;
        HandlerFn handler_;
        std::thread thread_;
    };
}
