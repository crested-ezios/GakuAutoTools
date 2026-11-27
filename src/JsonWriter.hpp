#pragma once

#include <cmath>
#include <cstdio>
#include <cstdint>
#include <string>
#include <string_view>

namespace GakuAutoTools::Json
{
    inline std::string Escape(std::string_view input)
    {
        std::string out;
        out.reserve(input.size() + 8);
        for (unsigned char c : input)
        {
            switch (c)
            {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\b': out += "\\b"; break;
            case '\f': out += "\\f"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20)
                {
                    char buf[8]{};
                    std::snprintf(buf, sizeof(buf), "\\u%04x", static_cast<unsigned int>(c));
                    out += buf;
                }
                else
                {
                    out.push_back(static_cast<char>(c));
                }
                break;
            }
        }
        return out;
    }

    inline std::string Quote(std::string_view input)
    {
        std::string out;
        out.reserve(input.size() + 2);
        out.push_back('"');
        out += Escape(input);
        out.push_back('"');
        return out;
    }

    inline std::string FormatDouble(double value)
    {
        if (!std::isfinite(value)) return "null";
        if (value == 0.0) return "0";
        char buf[64]{};
        std::snprintf(buf, sizeof(buf), "%.6g", value);
        std::string s(buf);
        if (s == "-0") s = "0";
        return s;
    }

    inline std::string FormatFloat(float value)
    {
        return FormatDouble(static_cast<double>(value));
    }

    class Builder
    {
    public:
        Builder() { out_.reserve(512); }

        void BeginObject() { MaybeComma(); out_.push_back('{'); needComma_.push_back(false); }
        void EndObject() { out_.push_back('}'); if (!needComma_.empty()) needComma_.pop_back(); SetNeedComma(); }
        void BeginArray() { MaybeComma(); out_.push_back('['); needComma_.push_back(false); }
        void EndArray() { out_.push_back(']'); if (!needComma_.empty()) needComma_.pop_back(); SetNeedComma(); }

        void Key(std::string_view key)
        {
            MaybeComma();
            out_.push_back('"');
            out_ += Escape(key);
            out_ += "\":";
            if (!needComma_.empty()) needComma_.back() = false;
        }

        void Null() { MaybeComma(); out_ += "null"; SetNeedComma(); }
        void Bool(bool v) { MaybeComma(); out_ += (v ? "true" : "false"); SetNeedComma(); }
        void Int(int64_t v)
        {
            MaybeComma();
            char buf[32]{};
            std::snprintf(buf, sizeof(buf), "%lld", static_cast<long long>(v));
            out_ += buf;
            SetNeedComma();
        }
        void UInt(uint64_t v)
        {
            MaybeComma();
            char buf[32]{};
            std::snprintf(buf, sizeof(buf), "%llu", static_cast<unsigned long long>(v));
            out_ += buf;
            SetNeedComma();
        }
        void Double(double v) { MaybeComma(); out_ += FormatDouble(v); SetNeedComma(); }
        void Float(float v) { MaybeComma(); out_ += FormatFloat(v); SetNeedComma(); }
        void String(std::string_view s)
        {
            MaybeComma();
            out_.push_back('"');
            out_ += Escape(s);
            out_.push_back('"');
            SetNeedComma();
        }
        void Raw(std::string_view rawJson) { MaybeComma(); out_ += rawJson; SetNeedComma(); }

        void KvBool(std::string_view k, bool v) { Key(k); Bool(v); }
        void KvInt(std::string_view k, int64_t v) { Key(k); Int(v); }
        void KvUInt(std::string_view k, uint64_t v) { Key(k); UInt(v); }
        void KvDouble(std::string_view k, double v) { Key(k); Double(v); }
        void KvFloat(std::string_view k, float v) { Key(k); Float(v); }
        void KvString(std::string_view k, std::string_view v) { Key(k); String(v); }
        void KvNull(std::string_view k) { Key(k); Null(); }

        const std::string& Str() const noexcept { return out_; }
        std::string Take() { return std::move(out_); }

    private:
        void MaybeComma()
        {
            if (!needComma_.empty() && needComma_.back())
                out_.push_back(',');
        }
        void SetNeedComma()
        {
            if (!needComma_.empty())
                needComma_.back() = true;
        }

        std::string out_;
        std::string needComma_;
    };
}
