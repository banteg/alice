// Feed concatenated Alice .dm3 files via stdin. Requires fnTech3's code/compat
// headers. See tools/README.md for the pinned revision and reproduction commands.
#include "alice_message_codec.hpp"

#include <cstdint>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

namespace codec = fntech3::alice::message;
using Bytes = std::vector<std::uint8_t>;

static void require(bool condition, const char *what) {
    if (!condition) throw std::runtime_error(what);
}

// fnTech3 expects LSB-first bits and uses negative widths for signed values.
struct Reader {
    const Bytes &data;
    size_t pos = 0;
    bool Good() const { return true; } // failures throw
    bool Fail() const { throw std::runtime_error("invalid entity"); }

    uint32_t Read(int width) {
        int n = width < 0 ? -width : width;
        require(n > 0 && n <= 32 && pos + n <= data.size() * 8, "truncated bit field");
        uint32_t value = 0;
        for (int i = 0; i < n; ++i, ++pos)
            value |= uint32_t((data[pos / 8] >> (pos % 8)) & 1) << i;
        if (width < 0 && n < 32 && (value >> (n - 1))) value |= ~uint32_t(0) << n;
        return value;
    }
};

// Compare the encoder's output directly with the corresponding input bits.
struct Compare : Reader {
    bool match = true;
    void Write(uint32_t value, int n) {
        if (n < 32) value &= (uint32_t(1) << n) - 1;
        match &= Read(n) == value;
    }
};

struct Stats {
    size_t files = 0, records = 0, states = 0, baselines = 0, exact = 0;
    size_t explicit_zeros = 0;
    std::map<size_t, size_t> zero_fields;
    std::set<std::string> maps, builds, rates, protocols;
};

// A recorded mask can transmit a zero even when the default is already zero.
// Once decoded, that information is lost. For a second, diagnostic comparison,
// force just those fields to be emitted by changing the encoder's reference,
// leaving the decoded values untouched. Still require every bit to match.
static bool matches_with_explicit_zeros(Reader begin, size_t end, codec::Entity base,
                                        const codec::Entity &entity, Stats &s) {
    Reader mask = begin;
    mask.Read(codec::kEntityNumberBits);
    if (mask.Read(1) || !mask.Read(1) || mask.Read(5) != codec::kRawVectorSymbol) return false;
    std::vector<size_t> zeros;
    for (auto field : codec::EntityFields) {
        if (mask.Read(1) && codec::Word(entity, field.offset) == 0 &&
            codec::Word(base, field.offset) == 0) {
            codec::SetWord(base, field.offset, 1);
            zeros.push_back(field.offset);
        }
    }
    Compare out{begin};
    if (zeros.empty() || !codec::WriteEntity(out, &base, &entity, true) || !out.match ||
        out.pos != end)
        return false;
    for (auto offset : zeros)
        ++s.zero_fields[offset];
    return true;
}

static std::string field(const std::string &info, const std::string &key) {
    const auto prefix = "\\" + key + "\\";
    auto start = info.find(prefix);
    require(start != std::string::npos, "missing server info field");
    start += prefix.size();
    return info.substr(start, info.find('\\', start) - start);
}

// Only inspect messages beginning with svc_gamestate. Skip snapshots and
// commands entirely. Baselines may start in the middle of a byte.
static void inspect(const Bytes &body, Stats &s) {
    Reader r{body};
    r.Read(8);  // svc_gamestate
    r.Read(32); // server command sequence
    bool server_info = false;
    codec::Entity base;
    codec::InitNullEntity(base);
    while (auto op = r.Read(8)) {
        if (op == 3) {
            auto index = r.Read(16);
            std::string text;
            while (auto c = r.Read(8))
                text.push_back(static_cast<char>(c));
            if (index == 0) {
                auto name = field(text, "mapname");
                s.maps.insert(name.substr(0, name.find('$')));
                s.builds.insert(field(text, "version"));
                s.rates.insert(field(text, "sv_fps"));
                s.protocols.insert(field(text, "protocol"));
                server_info = true;
            }
        } else if (op == 4) {
            const Reader begin = r;
            Compare out{begin};
            auto number = r.Read(codec::kEntityNumberBits);
            codec::Entity entity;
            require(codec::ReadEntity(r, &base, &entity, number), "decode failed");
            require(codec::WriteEntity(out, &base, &entity, true), "encode failed");
            ++s.baselines;
            if (out.match && out.pos == r.pos)
                ++s.exact;
            else if (matches_with_explicit_zeros(begin, r.pos, base, entity, s))
                ++s.explicit_zeros;
        } else {
            throw std::runtime_error("unexpected gamestate opcode " + std::to_string(op));
        }
    }
    require(server_info, "gamestate has no server info");
    require(body.size() * 8 - r.pos <= 8, "trailing gamestate data");
    ++s.states;
}

int main() {
    Stats s;
    bool start = true;
    try {
        Bytes header(8);
        while (std::cin.peek() != EOF) {
            require(bool(std::cin.read(reinterpret_cast<char *>(header.data()), 8)),
                    "short header");
            Reader h{header};
            auto seq = h.Read(32), len = h.Read(32);
            if (seq == UINT32_MAX && len == UINT32_MAX) {
                require(!start, "empty recording");
                ++s.files;
                start = true;
                continue;
            }
            require(len > 0 && len <= 49152, "invalid packet length");
            Bytes body(len);
            require(bool(std::cin.read(reinterpret_cast<char *>(body.data()), len)),
                    "short packet");
            require(!start || body[0] == 2, "missing initial gamestate");
            if (body[0] == 2) inspect(body, s);
            ++s.records;
            start = false;
        }
        require(!std::cin.bad() && start && s.files, "missing end marker or empty input");
        std::cout << "files=" << s.files << " records=" << s.records << " gamestates=" << s.states
                  << " maps=" << s.maps.size() << " exact_baselines=" << s.exact << "/"
                  << s.baselines << " explicit_zero_only=" << s.explicit_zeros
                  << " unexplained=" << s.baselines - s.exact - s.explicit_zeros << '\n';
        for (auto [offset, count] : s.zero_fields)
            std::cout << "explicit_zero[" << offset << "]=" << count << '\n';
        for (auto &v : s.builds)
            std::cout << "version=" << v << '\n';
        for (auto &v : s.protocols)
            std::cout << "protocol=" << v << '\n';
        for (auto &v : s.rates)
            std::cout << "sv_fps=" << v << '\n';
        for (auto &v : s.maps)
            std::cout << v << ' ';
        std::cout << '\n';
        return s.baselines != 0 && s.exact + s.explicit_zeros == s.baselines ? 0 : 1;
    } catch (const std::exception &e) {
        std::cerr << "Recording " << s.files + 1 << ", stream record " << s.records + 1
                  << " failed with " << e.what() << '\n';
        return 2;
    }
}
