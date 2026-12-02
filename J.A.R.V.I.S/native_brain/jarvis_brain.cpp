// jarvis_brain.cpp — Jarvis native cortex (C++17, zero external deps)
// Intent MLP (BoW/TF-IDF + bigrams + fuzzy char-3gram), calibrated OOD, multi-slot NER,
// AE + EWMA anomaly detector, dynamic persistent vector memory (LRU).
// Build: g++ -O3 -std=c++17 -shared -o jarvis_brain.dll jarvis_brain.cpp -static-libgcc -static-libstdc++
//        cl /O2 /std:c++17 /EHsc /LD jarvis_brain.cpp /Fe:jarvis_brain.dll
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <limits>
#include <map>
#include <mutex>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#if defined(_WIN32)
#  define JB_EXPORT extern "C" __declspec(dllexport)
#else
#  define JB_EXPORT extern "C" __attribute__((visibility("default")))
#endif

namespace {

constexpr uint32_t kMagic = 0x4A42524Eu;      // "JBRN"
constexpr uint32_t kMemMagic = 0x4D454D4Au;   // "JMEM"
constexpr int kMaxVocab = 100000;
constexpr int kMaxClasses = 5000;
constexpr int kMaxHidden = 4096;
constexpr uint64_t kMaxWeights = 32ull * 1024ull * 1024ull;
constexpr size_t kMaxText = 4096;
constexpr size_t kMaxTokens = 64;
constexpr size_t kMaxTokLen = 64;
constexpr size_t kGramBuckets = 8192;
constexpr size_t kAeFloats = 32 + 4 + 32 + 8 + 1;
constexpr float kTemperature = 1.35f;
constexpr float kEntropyPenalty = 0.5f;
constexpr float kFuzzyMinDice = 0.60f;

constexpr size_t kVecDim = 64;
constexpr size_t kMaxMem = 4096;
constexpr size_t kMemText = 192;
constexpr size_t kMaxKnowledge = 16384;
constexpr size_t kKnowledgeText = 32768;
constexpr uint32_t kKnowledgeMagic = 0x4E424B4Au; // "JKBN"

// 48 entradas: idêntico ao conjunto STOP de train_brain.py
const char* const kStops[] = {
  "o","a","os","as","um","uma","de","da","do","das","dos","e","ou","em",
  "no","na","nos","nas","por","para","com","sem","que","se","ao","aos",
  "pra","pro","me","meu","minha","eu","voce","ele","ela","isso","jarvis",
  "ei","hey","ola","favor","senhor","sr","please","the","to","for","with"
};

struct Workspace {
  std::vector<float> x, h, probs;
  std::vector<int32_t> nz;
  std::vector<uint16_t> hits;
  std::vector<int32_t> touched;
  std::vector<uint16_t> grams;
};

struct Model {
  int vocab_size = 0, num_classes = 0, hidden = 0;
  uint32_t version = 0;
  std::vector<std::string> vocab;
  std::unordered_map<std::string, int> tok2i;
  std::vector<std::string> labels;
  std::vector<float> W1, b1, W2, b2, idf;
  std::vector<float> ae_W1, ae_b1, ae_W2, ae_b2;
  float ae_threshold = 0.35f;
  std::vector<std::vector<int32_t>> buckets;
  std::vector<uint16_t> vgram_count;
  Workspace ws;
  bool has_idf = false;
  bool loaded = false;
};

struct Scratch {
  std::string norm;
  std::string bigram;
  std::array<std::string, kMaxTokens> toks;
  size_t ntok = 0;
};

struct MemSlot {
  std::array<float, kVecDim> vec;
  char text[kMemText];
  uint64_t last_used;
};

struct Ewma {
  float mean = 0.f, var = 0.f;
  uint32_t n = 0;
};

struct KnowledgeFact {
  std::string text;
  std::vector<std::string> tokens;
  std::unordered_map<std::string, uint16_t> frequencies;
  std::array<float, kVecDim> embedding{};
};

std::mutex g_mu;
Model g_model;
Scratch g_tok;
std::vector<MemSlot> g_mem;
std::vector<KnowledgeFact> g_knowledge;
std::unordered_map<std::string, size_t> g_knowledge_df;
double g_knowledge_avgdl = 0.0;
uint64_t g_tick = 0;
std::array<Ewma, 4> g_ew{};
std::atomic<uint64_t> g_infer_count{0};
std::atomic<uint64_t> g_anomaly_alerts{0};

// ---------- helpers ----------

bool rd(std::ifstream& in, void* dst, size_t n) {
  if (n == 0) return true;
  in.read(static_cast<char*>(dst), static_cast<std::streamsize>(n));
  return in.good() && static_cast<size_t>(in.gcount()) == n;
}

bool all_finite(const std::vector<float>& v) {
  for (float f : v) if (!std::isfinite(f)) return false;
  return true;
}

void copy_utf8(char* dst, size_t size, const char* src) {
  if (!dst || size == 0) return;
  if (!src) { dst[0] = '\0'; return; }
  size_t n = std::strlen(src);
  if (n >= size) {
    n = size - 1;
    while (n > 0 && (static_cast<unsigned char>(src[n]) & 0xC0u) == 0x80u) --n;
  }
  std::memcpy(dst, src, n);
  dst[n] = '\0';
}

size_t bounded_len(const char* s) {
  size_t n = 0;
  while (n < kMaxText && s[n] != '\0') ++n;
  return n;
}

bool is_digit(char c) { return c >= '0' && c <= '9'; }

char latin_base(uint32_t cp) {
  if (cp >= 0xE0 && cp <= 0xE5) return 'a';
  if (cp == 0xE7) return 'c';
  if (cp >= 0xE8 && cp <= 0xEB) return 'e';
  if (cp >= 0xEC && cp <= 0xEF) return 'i';
  if (cp == 0xF1) return 'n';
  if ((cp >= 0xF2 && cp <= 0xF6) || cp == 0xF8) return 'o';
  if (cp >= 0xF9 && cp <= 0xFC) return 'u';
  if (cp == 0xFD || cp == 0xFF) return 'y';
  return 0;
}

// UTF-8 -> ascii minusculo sem acentos. keep_sym: preserva '%', decimais e converte grau.
void normalize_utf8(const char* s, size_t n, bool keep_sym, std::string& out) {
  out.clear();
  size_t i = 0;
  while (i < n) {
    const unsigned char c = static_cast<unsigned char>(s[i]);
    if (c < 0x80) {
      char ch = static_cast<char>(c);
      if (ch >= 'A' && ch <= 'Z') ch = static_cast<char>(ch + 32);
      if ((ch >= 'a' && ch <= 'z') || is_digit(ch)) {
        out.push_back(ch);
      } else if (keep_sym && ch == '%') {
        out.push_back('%');
      } else if (keep_sym && (ch == '.' || ch == ',') && i > 0 && i + 1 < n &&
                 is_digit(s[i - 1]) && is_digit(s[i + 1])) {
        out.push_back('.');
      } else {
        out.push_back(' ');
      }
      ++i;
      continue;
    }
    size_t len = 0;
    if (c >= 0xC2 && c <= 0xDF) len = 2;
    else if (c >= 0xE0 && c <= 0xEF) len = 3;
    else if (c >= 0xF0 && c <= 0xF4) len = 4;
    bool valid = len > 0 && i + len <= n;
    for (size_t j = 1; valid && j < len; ++j) {
      const unsigned char continuation = static_cast<unsigned char>(s[i + j]);
      valid = (continuation & 0xC0u) == 0x80u;
      if (j == 1 && ((c == 0xE0 && continuation < 0xA0) ||
                     (c == 0xED && continuation >= 0xA0) ||
                     (c == 0xF0 && continuation < 0x90) ||
                     (c == 0xF4 && continuation >= 0x90))) {
        valid = false;
      }
    }
    if (!valid) {
      out.push_back(' ');
      ++i;
      continue;
    }
    const unsigned char c2 = static_cast<unsigned char>(s[i + 1]);
    if (c == 0xC3) {
      uint32_t cp = 0xC0u | (c2 & 0x3Fu);
      if (cp <= 0xDE && cp != 0xD7) cp += 0x20;
      const char b = latin_base(cp);
      out.push_back(b ? b : ' ');
      i += 2;
      continue;
    }
    if (c == 0xCC || (c == 0xCD && c2 <= 0xAF)) { // combining marks
      i += 2;
      continue;
    }
    if (keep_sym && c == 0xC2 && (c2 == 0xB0 || c2 == 0xBA)) {
      out.append(" grau ");
      i += 2;
      continue;
    }
    out.push_back(' ');
    i += len;
  }
}

bool is_stop(const char* p, size_t n) {
  for (const char* s : kStops) {
    if (std::strlen(s) == n && std::memcmp(s, p, n) == 0) return true;
  }
  return false;
}

void tokenize_norm(const std::string& norm, Scratch& sc) {
  sc.ntok = 0;
  const size_t n = norm.size();
  size_t i = 0;
  while (i < n && sc.ntok < kMaxTokens) {
    while (i < n && norm[i] == ' ') ++i;
    const size_t st = i;
    while (i < n && norm[i] != ' ') ++i;
    const size_t len = i - st;
    if (len >= 2 && len <= kMaxTokLen && !is_stop(norm.data() + st, len)) {
      sc.toks[sc.ntok].assign(norm, st, len);
      ++sc.ntok;
    }
  }
}

void tokenize_text(const char* text, Scratch& sc) {
  normalize_utf8(text, bounded_len(text), false, sc.norm);
  tokenize_norm(sc.norm, sc);
}

uint16_t gram_bucket(char a, char b, char c) {
  uint32_t v = (static_cast<uint32_t>(static_cast<unsigned char>(a)) << 16) |
               (static_cast<uint32_t>(static_cast<unsigned char>(b)) << 8) |
               static_cast<uint32_t>(static_cast<unsigned char>(c));
  v *= 2654435761u;
  return static_cast<uint16_t>(v >> 19);
}

void make_grams(const std::string& tok, std::vector<uint16_t>& out) {
  out.clear();
  std::string p;
  p.reserve(tok.size() + 2);
  p.push_back('^');
  p.append(tok);
  p.push_back('$');
  for (size_t i = 0; i + 2 < p.size(); ++i) out.push_back(gram_bucket(p[i], p[i + 1], p[i + 2]));
  std::sort(out.begin(), out.end());
  out.erase(std::unique(out.begin(), out.end()), out.end());
}

void build_index(Model& m) {
  m.buckets.assign(kGramBuckets, std::vector<int32_t>());
  m.vgram_count.assign(static_cast<size_t>(m.vocab_size), 0);
  std::vector<uint16_t> g;
  for (int i = 0; i < m.vocab_size; ++i) {
    make_grams(m.vocab[static_cast<size_t>(i)], g);
    m.vgram_count[static_cast<size_t>(i)] = static_cast<uint16_t>(g.size());
    for (uint16_t b : g) m.buckets[b].push_back(i);
  }
}

int fuzzy_lookup(Model& m, const std::string& tok, float& sim) {
  sim = 0.f;
  if (tok.size() < 4 || tok.size() > 48) return -1;
  Workspace& ws = m.ws;
  make_grams(tok, ws.grams);
  ws.touched.clear();
  for (uint16_t g : ws.grams) {
    for (int32_t id : m.buckets[g]) {
      uint16_t& h = ws.hits[static_cast<size_t>(id)];
      if (h == 0) ws.touched.push_back(id);
      ++h;
    }
  }
  const float na = static_cast<float>(ws.grams.size());
  int best = -1;
  float best_d = 0.f;
  for (int32_t id : ws.touched) {
    const size_t u = static_cast<size_t>(id);
    const float d = 2.f * static_cast<float>(ws.hits[u]) / (na + static_cast<float>(m.vgram_count[u]));
    const size_t vl = m.vocab[u].size();
    const size_t diff = vl > tok.size() ? vl - tok.size() : tok.size() - vl;
    if (diff <= 3 && (d > best_d || (d == best_d && best >= 0 && id < best))) {
      best_d = d;
      best = id;
    }
  }
  for (int32_t id : ws.touched) ws.hits[static_cast<size_t>(id)] = 0;
  ws.touched.clear();
  if (best >= 0 && best_d >= kFuzzyMinDice) { sim = best_d; return best; }
  return -1;
}

void add_feat(Workspace& ws, int idx, float v) {
  if (!(v > 0.f) || !std::isfinite(v)) return;
  float& r = ws.x[static_cast<size_t>(idx)];
  if (r == 0.f) ws.nz.push_back(idx);
  r += v;
}

void featurize(Model& m, Scratch& sc) {
  Workspace& ws = m.ws;
  ws.nz.clear();
  for (size_t k = 0; k < sc.ntok; ++k) {
    const std::string& t = sc.toks[k];
    auto it = m.tok2i.find(t);
    if (it != m.tok2i.end()) {
      add_feat(ws, it->second, m.has_idf ? m.idf[static_cast<size_t>(it->second)] : 1.f);
    } else {
      float sim = 0.f;
      const int id = fuzzy_lookup(m, t, sim);
      if (id >= 0) add_feat(ws, id, sim * (m.has_idf ? m.idf[static_cast<size_t>(id)] : 1.f));
    }
    if (k > 0) {
      sc.bigram.assign(sc.toks[k - 1]);
      sc.bigram.push_back('_');
      sc.bigram.append(t);
      auto bt = m.tok2i.find(sc.bigram);
      if (bt != m.tok2i.end())
        add_feat(ws, bt->second, m.has_idf ? m.idf[static_cast<size_t>(bt->second)] : 1.f);
    }
  }
}

void clear_features(Workspace& ws) {
  for (int32_t i : ws.nz) ws.x[static_cast<size_t>(i)] = 0.f;
  ws.nz.clear();
}

// ---------- model loading ----------

bool load_model_file(const char* path, Model& m) {
  std::ifstream in(path, std::ios::binary);
  if (!in) return false;
  in.seekg(0, std::ios::end);
  const std::streamoff fsz = in.tellg();
  if (fsz < 20) return false;
  in.seekg(0, std::ios::beg);
  if (!in) return false;
  auto remaining = [&]() -> uint64_t {
    const std::streamoff p = in.tellg();
    if (p < 0 || p > fsz) return 0;
    return static_cast<uint64_t>(fsz - p);
  };

  uint32_t magic = 0, ver = 0;
  int32_t V = 0, C = 0, H = 0;
  if (!rd(in, &magic, 4) || !rd(in, &ver, 4)) return false;
  if (magic != kMagic || ver < 1 || ver > 3) return false;
  if (!rd(in, &V, 4) || !rd(in, &C, 4) || !rd(in, &H, 4)) return false;
  if (V <= 0 || C <= 0 || H <= 0 || V > kMaxVocab || C > kMaxClasses || H > kMaxHidden) return false;

  const uint64_t nW1 = static_cast<uint64_t>(H) * static_cast<uint64_t>(V);
  const uint64_t nW2 = static_cast<uint64_t>(C) * static_cast<uint64_t>(H);
  if (nW1 > kMaxWeights || nW2 > kMaxWeights) return false;
  const uint64_t need = 2ull * static_cast<uint64_t>(V) + 2ull * static_cast<uint64_t>(C) +
                        4ull * (nW1 + static_cast<uint64_t>(H) + nW2 + static_cast<uint64_t>(C)) +
                        (ver >= 3 ? 4ull * static_cast<uint64_t>(V) : 0ull);
  if (remaining() < need) return false;

  m.vocab_size = V; m.num_classes = C; m.hidden = H; m.version = ver;
  m.vocab.resize(static_cast<size_t>(V));
  m.tok2i.reserve(static_cast<size_t>(V) * 2);
  for (int i = 0; i < V; ++i) {
    uint16_t len = 0;
    if (!rd(in, &len, 2) || len == 0 || len > 128) return false;
    std::string& t = m.vocab[static_cast<size_t>(i)];
    t.resize(len);
    if (!rd(in, &t[0], len)) return false;
    m.tok2i.emplace(t, i);
  }
  m.labels.resize(static_cast<size_t>(C));
  for (int k = 0; k < C; ++k) {
    uint16_t len = 0;
    if (!rd(in, &len, 2) || len > 256) return false;
    std::string& l = m.labels[static_cast<size_t>(k)];
    l.resize(len);
    if (len && !rd(in, &l[0], len)) return false;
  }

  m.W1.resize(static_cast<size_t>(nW1));
  m.b1.resize(static_cast<size_t>(H));
  m.W2.resize(static_cast<size_t>(nW2));
  m.b2.resize(static_cast<size_t>(C));
  if (!rd(in, m.W1.data(), m.W1.size() * 4) || !rd(in, m.b1.data(), m.b1.size() * 4) ||
      !rd(in, m.W2.data(), m.W2.size() * 4) || !rd(in, m.b2.data(), m.b2.size() * 4)) return false;
  if (!all_finite(m.W1) || !all_finite(m.b1) || !all_finite(m.W2) || !all_finite(m.b2)) return false;

  m.ae_W1.assign(32, 0.1f); m.ae_b1.assign(4, 0.f);
  m.ae_W2.assign(32, 0.1f); m.ae_b2.assign(8, 0.f);
  m.ae_threshold = 0.35f;
  if (ver >= 2) {
    const uint64_t rem = remaining();
    const uint64_t idf_bytes = ver >= 3 ? 4ull * static_cast<uint64_t>(V) : 0ull;
    const uint64_t ae_bytes = kAeFloats * 4ull;
    if (rem >= ae_bytes + idf_bytes) {
      float thr = 0.f;
      if (!rd(in, m.ae_W1.data(), 32 * 4) || !rd(in, m.ae_b1.data(), 4 * 4) ||
          !rd(in, m.ae_W2.data(), 32 * 4) || !rd(in, m.ae_b2.data(), 8 * 4) ||
          !rd(in, &thr, 4)) return false;
      if (!all_finite(m.ae_W1) || !all_finite(m.ae_b1) || !all_finite(m.ae_W2) ||
          !all_finite(m.ae_b2) || !std::isfinite(thr) || !(thr > 0.f)) return false;
      m.ae_threshold = std::min(std::max(thr, 0.01f), 10.f);
    } else if (ver >= 3 || rem != 0) {
      return false;
    }
  }

  if (ver >= 3) {
    m.idf.resize(static_cast<size_t>(V));
    if (!rd(in, m.idf.data(), m.idf.size() * 4) || !all_finite(m.idf)) return false;
    for (float& f : m.idf) f = std::min(std::max(f, 0.f), 100.f);
    m.has_idf = true;
  }
  if (remaining() != 0) return false;

  build_index(m);
  Workspace& ws = m.ws;
  ws.x.assign(static_cast<size_t>(V), 0.f);
  ws.h.assign(static_cast<size_t>(H), 0.f);
  ws.probs.assign(static_cast<size_t>(C), 0.f);
  ws.hits.assign(static_cast<size_t>(V), 0);
  ws.nz.reserve(256);
  ws.touched.reserve(1024);
  ws.grams.reserve(80);
  m.loaded = true;
  return true;
}

// ---------- anomaly ----------

float sanitize(float v, float lo, float hi) {
  if (!std::isfinite(v)) return lo;
  return std::min(std::max(v, lo), hi);
}

float ae_error(const Model& m, const float* x8) {
  if (m.ae_W1.size() != 32 || m.ae_b1.size() != 4 || m.ae_W2.size() != 32 || m.ae_b2.size() != 8) return 0.f;
  float h[4] = {0.f, 0.f, 0.f, 0.f};
  for (size_t j = 0; j < 4; ++j) {
    float s = m.ae_b1[j];
    for (size_t i = 0; i < 8; ++i) s += m.ae_W1[j * 8 + i] * x8[i];
    h[j] = s > 0.f ? s : 0.f;
  }
  float err = 0.f;
  for (size_t i = 0; i < 8; ++i) {
    float s = m.ae_b2[i];
    for (size_t j = 0; j < 4; ++j) s += m.ae_W2[i * 4 + j] * h[j];
    const float d = s - x8[i];
    err += d * d;
  }
  const float r = std::sqrt(err / 8.f);
  return std::isfinite(r) ? r : 0.f;
}

float ewma_z(Ewma& e, float x) {
  constexpr float a = 2.f / 33.f; // janela efetiva ~32 amostras
  constexpr float sd_floor = 0.03f;
  constexpr uint32_t warm = 8;
  float z = 0.f, used = x;
  if (e.n >= warm) {
    const float den = std::max(std::sqrt(e.var), sd_floor);
    z = std::fabs(x - e.mean) / den;
    used = std::min(std::max(x, e.mean - 4.f * den), e.mean + 4.f * den);
  }
  if (e.n == 0) {
    e.mean = x; e.var = 0.f;
  } else {
    const float d = used - e.mean;
    e.mean += a * d;
    e.var = (1.f - a) * (e.var + a * d * d);
  }
  if (e.n < 1000000u) ++e.n;
  return std::isfinite(z) ? z : 0.f;
}

// ---------- NER ----------

bool starts_with(const std::string& s, const char* p) {
  const size_t n = std::strlen(p);
  return s.size() >= n && s.compare(0, n, p) == 0;
}

bool word_is(const std::string& w, const char* base) {
  const size_t n = std::strlen(base);
  return w.size() >= n && w.size() <= n + 2 && w.compare(0, n, base) == 0;
}

bool split_num(const std::string& w, std::string& num, std::string& suffix) {
  size_t i = 0;
  while (i < w.size() && is_digit(w[i])) ++i;
  if (i == 0) return false;
  if (i + 1 < w.size() && w[i] == '.' && is_digit(w[i + 1])) {
    ++i;
    while (i < w.size() && is_digit(w[i])) ++i;
  }
  num = w.substr(0, i);
  suffix = w.substr(i);
  return true;
}

enum class Unit { None, Pct, Temp, Min, Sec };

Unit classify_unit(const std::string& u, const std::string& u2) {
  if (u.empty()) return Unit::None;
  if (u[0] == '%' || starts_with(u, "porcento") || starts_with(u, "percent") ||
      (u == "por" && starts_with(u2, "cento"))) return Unit::Pct;
  if (starts_with(u, "grau") || starts_with(u, "celsius") || u == "c" || u == "oc") return Unit::Temp;
  if (starts_with(u, "min")) return Unit::Min;
  if (starts_with(u, "seg") || starts_with(u, "sec") || u == "s") return Unit::Sec;
  return Unit::None;
}

void json_escape(std::string& o, const std::string& s) {
  for (char ch : s) {
    const unsigned char c = static_cast<unsigned char>(ch);
    switch (c) {
      case '"': o += "\\\""; break;
      case '\\': o += "\\\\"; break;
      case '\b': o += "\\b"; break;
      case '\f': o += "\\f"; break;
      case '\n': o += "\\n"; break;
      case '\r': o += "\\r"; break;
      case '\t': o += "\\t"; break;
      default:
        if (c < 0x20) {
          char buf[8];
          std::snprintf(buf, sizeof(buf), "\\u%04x", static_cast<unsigned>(c));
          o += buf;
        } else {
          o.push_back(ch);
        }
    }
  }
}

void append_kv(std::string& js, bool& first, const char* key, const std::string& val) {
  if (!first) js.push_back(',');
  first = false;
  js.push_back('"');
  json_escape(js, key);
  js += "\":\"";
  json_escape(js, val);
  js.push_back('"');
}

std::string topic_from_query(const std::string& normalized);

void extract_entities_json(const char* text, char* out, size_t out_sz) {
  std::string n;
  normalize_utf8(text, bounded_len(text), true, n);
  std::vector<std::string> words;
  {
    size_t i = 0;
    while (i < n.size()) {
      while (i < n.size() && n[i] == ' ') ++i;
      const size_t st = i;
      while (i < n.size() && n[i] != ' ') ++i;
      if (i > st) words.emplace_back(n, st, i - st);
    }
  }
  static const char* const rooms[] = {"sala","quarto","cozinha","banheiro","escritorio","garagem","jardim","varanda"};
  struct AppMap { const char* word; const char* canon; };
  static const AppMap apps[] = {
    {"chrome","chrome"},{"firefox","firefox"},{"edge","edge"},{"notepad","notepad"},
    {"code","code"},{"vscode","code"},{"calc","calc"},{"calculadora","calc"},
    {"spotify","spotify"},{"discord","discord"}
  };
  std::string room, app, number, pct, temp, dmin, dsec;
  for (const std::string& w : words) {
    if (room.empty()) for (const char* r : rooms) if (word_is(w, r)) { room = r; break; }
    if (app.empty()) for (const AppMap& a : apps) if (word_is(w, a.word)) { app = a.canon; break; }
  }
  const std::string empty;
  for (size_t i = 0; i < words.size(); ++i) {
    std::string num, suf;
    if (!split_num(words[i], num, suf)) continue;
    if (number.empty()) number = num;
    const std::string& u = suf.empty() ? (i + 1 < words.size() ? words[i + 1] : empty) : suf;
    const std::string& u2 = suf.empty() ? (i + 2 < words.size() ? words[i + 2] : empty)
                                        : (i + 1 < words.size() ? words[i + 1] : empty);
    switch (classify_unit(u, u2)) {
      case Unit::Pct: if (pct.empty()) pct = num; break;
      case Unit::Temp: if (temp.empty()) temp = num; break;
      case Unit::Min: if (dmin.empty()) dmin = num; break;
      case Unit::Sec: if (dsec.empty()) dsec = num; break;
      default: break;
    }
  }
  const std::string original = text ? std::string(text, bounded_len(text)) : empty;
  std::string url;
  size_t url_start = original.find("https://");
  if (url_start == std::string::npos) url_start = original.find("http://");
  if (url_start == std::string::npos) url_start = original.find("www.");
  if (url_start != std::string::npos) {
    size_t url_end = url_start;
    while (url_end < original.size() &&
           original[url_end] != ' ' && original[url_end] != '\n' &&
           original[url_end] != '\r' && original[url_end] != '"' &&
           original[url_end] != '\'') ++url_end;
    url = original.substr(url_start, url_end - url_start);
    while (!url.empty() && (url.back() == '.' || url.back() == ',' ||
                             url.back() == ')' || url.back() == ';')) url.pop_back();
  }
  std::string file_ext;
  const size_t dot = original.find_last_of('.');
  if (dot != std::string::npos && dot + 1 < original.size()) {
    size_t end = dot + 1;
    while (end < original.size() &&
           ((original[end] >= 'a' && original[end] <= 'z') ||
            (original[end] >= 'A' && original[end] <= 'Z') ||
            is_digit(original[end]))) ++end;
    if (end > dot + 1 && end - dot <= 12) {
      file_ext = original.substr(dot + 1, end - dot - 1);
      for (char& c : file_ext) if (c >= 'A' && c <= 'Z') c = static_cast<char>(c + 32);
    }
  }
  std::string direction;
  if (n.find("aument") != std::string::npos || n.find("subir") != std::string::npos ||
      n.find("acima") != std::string::npos || n.find("para cima") != std::string::npos) direction = "up";
  else if (n.find("diminu") != std::string::npos || n.find("abaix") != std::string::npos ||
           n.find("para baixo") != std::string::npos) direction = "down";
  else if (n.find("maximo") != std::string::npos || n.find("maximizar") != std::string::npos ||
           n.find("no max") != std::string::npos) direction = "max";
  else if (n.find("minimo") != std::string::npos || n.find("minimizar") != std::string::npos ||
           n.find("no min") != std::string::npos) direction = "min";
  const std::string topic = topic_from_query(n);
  std::string js = "{";
  bool first = true;
  if (!room.empty()) append_kv(js, first, "room", room);
  if (!app.empty()) append_kv(js, first, "app", app);
  if (!number.empty()) append_kv(js, first, "number", number);
  if (!pct.empty()) append_kv(js, first, "percentage", pct);
  if (!temp.empty()) append_kv(js, first, "temperature_c", temp);
  if (!dmin.empty()) append_kv(js, first, "delay_min", dmin);
  if (!dsec.empty()) append_kv(js, first, "delay_sec", dsec);
  if (!topic.empty()) append_kv(js, first, "topic", topic);
  if (!url.empty()) append_kv(js, first, "url", url);
  if (!file_ext.empty()) append_kv(js, first, "file_ext", file_ext);
  if (!direction.empty()) append_kv(js, first, "direction", direction);
  js.push_back('}');
  if (js.size() >= out_sz) js = "{}";
  copy_utf8(out, out_sz, js.c_str());
}

// ---------- vector memory ----------

uint32_t fnv_mix(const char* p, size_t n, uint32_t seed) {
  uint32_t h = 2166136261u ^ seed;
  for (size_t i = 0; i < n; ++i) { h ^= static_cast<unsigned char>(p[i]); h *= 16777619u; }
  h ^= h >> 16; h *= 0x85EBCA6Bu; h ^= h >> 13; h *= 0xC2B2AE35u; h ^= h >> 16;
  return h;
}

void emb_add(float* out, uint32_t h, float w) {
  out[h % kVecDim] += ((h >> 20) & 1u) ? w : -w;
}

bool hash_embed(const Scratch& sc, float* out) {
  for (size_t i = 0; i < kVecDim; ++i) out[i] = 0.f;
  if (sc.ntok == 0) return false;
  char g[3];
  for (size_t k = 0; k < sc.ntok; ++k) {
    const std::string& t = sc.toks[k];
    emb_add(out, fnv_mix(t.data(), t.size(), 1u), 1.f);
    std::string p = "^" + t + "$";
    for (size_t i = 0; i + 2 < p.size(); ++i) {
      g[0] = p[i]; g[1] = p[i + 1]; g[2] = p[i + 2];
      emb_add(out, fnv_mix(g, 3, 3u), 0.35f);
    }
    if (k > 0) {
      const std::string& a = sc.toks[k - 1];
      uint32_t h = fnv_mix(a.data(), a.size(), 2u);
      h ^= fnv_mix(t.data(), t.size(), 7u) + 0x9E3779B9u + (h << 6) + (h >> 2);
      emb_add(out, h, 0.7f);
    }
  }
  float nn = 0.f;
  for (size_t i = 0; i < kVecDim; ++i) nn += out[i] * out[i];
  nn = std::sqrt(nn);
  if (!(nn > 1e-8f)) return false;
  for (size_t i = 0; i < kVecDim; ++i) out[i] /= nn;
  return true;
}

float cosine(const float* a, const float* b) {
  float s = 0.f;
  for (size_t i = 0; i < kVecDim; ++i) s += a[i] * b[i];
  return s;
}

void rebuild_knowledge_index() {
  g_knowledge_df.clear();
  g_knowledge_avgdl = 0.0;
  for (KnowledgeFact& fact : g_knowledge) {
    Scratch sc;
    normalize_utf8(fact.text.data(), fact.text.size(), false, sc.norm);
    tokenize_norm(sc.norm, sc);
    fact.tokens.assign(sc.toks.begin(), sc.toks.begin() + static_cast<std::ptrdiff_t>(sc.ntok));
    fact.frequencies.clear();
    for (const std::string& token : fact.tokens) {
      uint16_t& count = fact.frequencies[token];
      if (count < std::numeric_limits<uint16_t>::max()) ++count;
    }
    for (const auto& item : fact.frequencies) ++g_knowledge_df[item.first];
    g_knowledge_avgdl += static_cast<double>(fact.tokens.size());
    hash_embed(sc, fact.embedding.data());
  }
  if (!g_knowledge.empty()) g_knowledge_avgdl /= static_cast<double>(g_knowledge.size());
}

bool add_knowledge_fact(const std::string& text) {
  if (text.empty() || text.size() > kKnowledgeText || g_knowledge.size() >= kMaxKnowledge) return false;
  if (std::any_of(g_knowledge.begin(), g_knowledge.end(),
                  [&](const KnowledgeFact& item) { return item.text == text; })) return true;
  Scratch sc;
  normalize_utf8(text.data(), text.size(), false, sc.norm);
  tokenize_norm(sc.norm, sc);
  if (sc.ntok == 0) return false;
  KnowledgeFact fact;
  fact.text = text;
  fact.tokens.assign(sc.toks.begin(), sc.toks.begin() + static_cast<std::ptrdiff_t>(sc.ntok));
  for (const std::string& token : fact.tokens) {
    uint16_t& count = fact.frequencies[token];
    if (count < std::numeric_limits<uint16_t>::max()) ++count;
  }
  hash_embed(sc, fact.embedding.data());
  for (const auto& item : fact.frequencies) ++g_knowledge_df[item.first];
  g_knowledge_avgdl =
      (g_knowledge_avgdl * static_cast<double>(g_knowledge.size()) +
       static_cast<double>(fact.tokens.size())) /
      static_cast<double>(g_knowledge.size() + 1);
  g_knowledge.push_back(std::move(fact));
  return true;
}

struct KnowledgeHit {
  size_t index = 0;
  float score = 0.f;
};

std::vector<KnowledgeHit> search_knowledge(const std::string& query, size_t limit) {
  std::vector<KnowledgeHit> hits;
  if (g_knowledge.empty()) return hits;
  Scratch sc;
  normalize_utf8(query.data(), query.size(), false, sc.norm);
  tokenize_norm(sc.norm, sc);
  if (sc.ntok == 0) return hits;
  std::array<float, kVecDim> query_embedding{};
  hash_embed(sc, query_embedding.data());
  std::unordered_set<std::string> terms(sc.toks.begin(), sc.toks.begin() +
                                        static_cast<std::ptrdiff_t>(sc.ntok));
  constexpr double k1 = 1.5;
  constexpr double b = 0.75;
  const double n_docs = static_cast<double>(g_knowledge.size());
  for (size_t i = 0; i < g_knowledge.size(); ++i) {
    const KnowledgeFact& fact = g_knowledge[i];
    double bm25 = 0.0;
    const double dl = static_cast<double>(fact.tokens.size());
    for (const std::string& term : terms) {
      auto tf_it = fact.frequencies.find(term);
      if (tf_it == fact.frequencies.end()) continue;
      const auto df_it = g_knowledge_df.find(term);
      const double df = df_it == g_knowledge_df.end() ? 0.0 : static_cast<double>(df_it->second);
      const double idf = std::log(1.0 + (n_docs - df + 0.5) / (df + 0.5));
      const double tf = static_cast<double>(tf_it->second);
      bm25 += idf * tf * (k1 + 1.0) /
              (tf + k1 * (1.0 - b + b * dl / std::max(1.0, g_knowledge_avgdl)));
    }
    const float semantic = std::max(0.f, cosine(query_embedding.data(), fact.embedding.data()));
    const float lexical = static_cast<float>(bm25 / (bm25 + 4.0));
    const float score = 0.72f * lexical + 0.28f * semantic;
    if (score > 0.035f) hits.push_back({i, score});
  }
  std::partial_sort(hits.begin(), hits.begin() + static_cast<std::ptrdiff_t>(
                        std::min(limit, hits.size())), hits.end(),
                    [](const KnowledgeHit& a, const KnowledgeHit& b) {
                      return a.score > b.score;
                    });
  if (hits.size() > limit) hits.resize(limit);
  return hits;
}

std::string json_unquote(const std::string& value) {
  std::string result;
  result.reserve(value.size());
  bool escaped = false;
  for (char c : value) {
    if (escaped) {
      switch (c) {
        case 'n': result.push_back('\n'); break;
        case 'r': result.push_back('\r'); break;
        case 't': result.push_back('\t'); break;
        default: result.push_back(c); break;
      }
      escaped = false;
    } else if (c == '\\') {
      escaped = true;
    } else {
      result.push_back(c);
    }
  }
  if (escaped) result.push_back('\\');
  return result;
}

std::vector<std::string> context_texts(const char* context_json) {
  std::vector<std::string> texts;
  if (!context_json) return texts;
  const std::string json(context_json, bounded_len(context_json));
  const std::string key = "\"text\"";
  size_t pos = 0;
  while ((pos = json.find(key, pos)) != std::string::npos && texts.size() < 8) {
    pos += key.size();
    pos = json.find(':', pos);
    if (pos == std::string::npos) break;
    pos = json.find('"', pos + 1);
    if (pos == std::string::npos) break;
    const size_t start = ++pos;
    bool escaped = false;
    while (pos < json.size()) {
      if (!escaped && json[pos] == '"') break;
      if (!escaped && json[pos] == '\\') escaped = true;
      else escaped = false;
      ++pos;
    }
    if (pos >= json.size()) break;
    std::string text = json_unquote(json.substr(start, pos - start));
    if (!text.empty()) texts.push_back(std::move(text));
    ++pos;
  }
  return texts;
}

std::string discourse_intent(const std::string& normalized) {
  if (normalized.find("roteiro de estudos") != std::string::npos ||
      normalized.find("plano de estudos") != std::string::npos ||
      normalized.find("passo a passo") != std::string::npos ||
      normalized.find("como aprender") != std::string::npos ||
      normalized.find("aprender ") != std::string::npos) return "study_plan";
  if (normalized.find("resuma") != std::string::npos ||
      normalized.find("resumo") != std::string::npos ||
      normalized.find("sintetize") != std::string::npos ||
      normalized.find("sintese") != std::string::npos) return "summarize";
  if (normalized.find("explique") != std::string::npos ||
      normalized.find("o que e") != std::string::npos ||
      normalized.find("como funciona") != std::string::npos ||
      normalized.find("defina ") != std::string::npos) return "explain";
  if (normalized.find("oi") == 0 || normalized.find("ola") == 0 ||
      normalized.find("bom dia") == 0 || normalized.find("boa tarde") == 0 ||
      normalized.find("boa noite") == 0 || normalized.find("quem e voce") != std::string::npos ||
      normalized.find("como voce esta") != std::string::npos ||
      normalized.find("conte uma piada") != std::string::npos) return "chat";
  return "qa";
}

std::string topic_from_query(const std::string& normalized) {
  static const std::unordered_set<std::string> remove = {
    "o", "a", "os", "as", "um", "uma", "de", "da", "do", "das", "dos",
    "e", "ou", "em", "no", "na", "nos", "nas", "por", "para", "com",
    "que", "se", "ao", "aos", "me", "meu", "minha", "eu", "voce",
    "explique", "explica", "explique-me", "como", "funciona", "funcionam",
    "que", "o", "e", "crie", "criar", "roteiro", "estudos", "plano",
    "resuma", "resumo", "sintetize", "passo", "passos", "sobre", "fale",
    "falar", "diga", "defina", "qual", "quais", "porque"
  };
  Scratch sc;
  normalize_utf8(normalized.data(), normalized.size(), false, sc.norm);
  tokenize_norm(sc.norm, sc);
  std::string topic;
  for (size_t i = 0; i < sc.ntok; ++i) {
    const std::string& token = sc.toks[i];
    if (remove.find(token) != remove.end()) continue;
    if (!topic.empty()) topic.push_back(' ');
    topic += token;
  }
  return topic;
}

} // namespace

// ---------- C ABI ----------

JB_EXPORT int load_model(const char* path) {
  if (!path) return 0;
  Model m;
  if (!load_model_file(path, m)) return 0;
  std::lock_guard<std::mutex> lock(g_mu);
  g_model = std::move(m);
  for (Ewma& e : g_ew) e = Ewma();
  return 1;
}

JB_EXPORT int reload_model(const char* path) { return load_model(path); }

JB_EXPORT float predict_intent(const char* text, char* out_label, int out_label_size) {
  if (!out_label || out_label_size < 2) return 0.f;
  out_label[0] = '\0';
  if (!text) return 0.f;
  std::lock_guard<std::mutex> lock(g_mu);
  if (!g_model.loaded) return 0.f;
  Model& m = g_model;
  Workspace& ws = m.ws;
  tokenize_text(text, g_tok);
  featurize(m, g_tok);
  if (ws.nz.empty()) { g_infer_count.fetch_add(1); return 0.f; }

  float nn = 0.f;
  for (int32_t i : ws.nz) { const float v = ws.x[static_cast<size_t>(i)]; nn += v * v; }
  nn = std::sqrt(nn);
  if (!(nn > 1e-8f) || !std::isfinite(nn)) { clear_features(ws); return 0.f; }
  for (int32_t i : ws.nz) ws.x[static_cast<size_t>(i)] /= nn;

  const size_t V = static_cast<size_t>(m.vocab_size);
  const size_t H = static_cast<size_t>(m.hidden);
  const size_t C = static_cast<size_t>(m.num_classes);
  for (size_t j = 0; j < H; ++j) {
    float s = m.b1[j];
    const float* row = &m.W1[j * V];
    for (int32_t i : ws.nz) s += row[static_cast<size_t>(i)] * ws.x[static_cast<size_t>(i)];
    ws.h[j] = s > 0.f ? s : 0.f;
  }
  clear_features(ws);

  bool finite = true;
  float mx = -3.0e38f;
  for (size_t k = 0; k < C; ++k) {
    float s = m.b2[k];
    const float* row = &m.W2[k * H];
    for (size_t j = 0; j < H; ++j) s += row[j] * ws.h[j];
    s /= kTemperature;
    if (!std::isfinite(s)) { finite = false; break; }
    ws.probs[k] = s;
    if (s > mx) mx = s;
  }
  if (!finite) return 0.f;
  float sum = 0.f;
  for (size_t k = 0; k < C; ++k) { ws.probs[k] = std::exp(ws.probs[k] - mx); sum += ws.probs[k]; }
  if (!(sum > 1e-12f)) return 0.f;
  size_t best = 0;
  float ent = 0.f;
  for (size_t k = 0; k < C; ++k) {
    ws.probs[k] /= sum;
    if (ws.probs[k] > ws.probs[best]) best = k;
    if (ws.probs[k] > 1e-12f) ent -= ws.probs[k] * std::log(ws.probs[k]);
  }
  float hn = 0.f;
  if (C > 1) hn = ent / std::log(static_cast<float>(C));
  hn = std::min(std::max(hn, 0.f), 1.f);
  float conf = ws.probs[best] * (1.f - kEntropyPenalty * hn);
  conf = std::min(std::max(conf, 0.f), 1.f);
  copy_utf8(out_label, static_cast<size_t>(out_label_size), m.labels[best].c_str());
  g_infer_count.fetch_add(1);
  return conf;
}

JB_EXPORT int extract_entities(const char* text, char* out_json, int out_size) {
  if (!text || !out_json || out_size < 3) return 0;
  std::lock_guard<std::mutex> lock(g_mu);
  extract_entities_json(text, out_json, static_cast<size_t>(out_size));
  return 1;
}

JB_EXPORT float routine_prior(int hour, int weekday, char* out_suggestion, int out_size) {
  if (!out_suggestion || out_size < 8) return 0.f;
  const char* msg = "Sistemas em espera, senhor.";
  float p = 0.35f;
  if (hour >= 6 && hour <= 9) { msg = "Senhor, preparei seu ambiente habitual de trabalho. Deseja iniciar o protocolo?"; p = 0.72f; }
  else if (hour >= 12 && hour <= 14) { msg = "Horario de intervalo detectado. Posso ajustar iluminacao e som ambiente."; p = 0.55f; }
  else if (hour >= 18 && hour <= 22) { msg = "Modo noturno disponivel. Deseja reduzir brilho e ativar cenario casa?"; p = 0.60f; }
  else if (hour >= 0 && hour < 5) { msg = "Ciclo de baixa atividade. Engenheiro noturno pode rodar manutencao."; p = 0.48f; }
  if (weekday == 0 || weekday == 6) p *= 0.85f;
  copy_utf8(out_suggestion, static_cast<size_t>(out_size), msg);
  return p;
}

JB_EXPORT float check_anomaly(float cpu, float ram, float net_in, float net_out,
                              float proc_count, float disk, float gpu, float temp) {
  std::lock_guard<std::mutex> lock(g_mu);
  float x[8] = {
    sanitize(cpu / 100.f, 0.f, 10.f), sanitize(ram / 100.f, 0.f, 10.f),
    sanitize(net_in / 100.f, 0.f, 10.f), sanitize(net_out / 100.f, 0.f, 10.f),
    sanitize(proc_count / 500.f, 0.f, 10.f), sanitize(disk / 100.f, 0.f, 10.f),
    sanitize(gpu / 100.f, 0.f, 10.f), sanitize(temp / 100.f, 0.f, 10.f)
  };
  const float thr = g_model.ae_threshold;
  const float ae = ae_error(g_model, x);
  float zmax = ewma_z(g_ew[0], x[0]);
  zmax = std::max(zmax, ewma_z(g_ew[1], x[1]));
  zmax = std::max(zmax, ewma_z(g_ew[2], x[2] + x[3]));
  zmax = std::max(zmax, ewma_z(g_ew[3], x[7]));
  const float t = thr * std::max(0.f, zmax - 2.f) / 2.f;
  float score = std::sqrt(ae * ae + t * t);
  if (!std::isfinite(score)) score = 0.f;
  if (score > thr) g_anomaly_alerts.fetch_add(1);
  return score;
}

JB_EXPORT int memory_add(const char* text) {
  if (!text) return 0;
  std::lock_guard<std::mutex> lock(g_mu);
  tokenize_text(text, g_tok);
  MemSlot s{};
  if (!hash_embed(g_tok, s.vec.data())) return 0;
  copy_utf8(s.text, kMemText, text);
  s.last_used = ++g_tick;
  for (MemSlot& e : g_mem) {
    if (std::strcmp(e.text, s.text) == 0) { e = s; return 1; }
  }
  if (g_mem.size() < kMaxMem) {
    g_mem.push_back(s);
  } else {
    size_t lru = 0;
    for (size_t i = 1; i < g_mem.size(); ++i) if (g_mem[i].last_used < g_mem[lru].last_used) lru = i;
    g_mem[lru] = s;
  }
  return 1;
}

JB_EXPORT float memory_search(const char* query, char* out_text, int out_size) {
  if (!out_text || out_size < 2) return 0.f;
  out_text[0] = '\0';
  if (!query) return 0.f;
  std::lock_guard<std::mutex> lock(g_mu);
  if (g_mem.empty()) return 0.f;
  tokenize_text(query, g_tok);
  float q[kVecDim];
  if (!hash_embed(g_tok, q)) return 0.f;
  float best = -2.f;
  size_t bi = g_mem.size();
  for (size_t i = 0; i < g_mem.size(); ++i) {
    const float c = cosine(q, g_mem[i].vec.data());
    if (c > best) { best = c; bi = i; }
  }
  if (bi >= g_mem.size()) return 0.f;
  g_mem[bi].last_used = ++g_tick;
  copy_utf8(out_text, static_cast<size_t>(out_size), g_mem[bi].text);
  return best;
}

JB_EXPORT int memory_save(const char* path) {
  if (!path) return 0;
  const std::string tmp = std::string(path) + ".tmp";
  {
    std::lock_guard<std::mutex> lock(g_mu);
    std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
    if (!out) return 0;
    std::vector<size_t> order(g_mem.size());
    for (size_t i = 0; i < order.size(); ++i) order[i] = i;
    std::sort(order.begin(), order.end(),
              [](size_t a, size_t b) { return g_mem[a].last_used < g_mem[b].last_used; });
    const uint32_t hdr[4] = {kMemMagic, 1u, static_cast<uint32_t>(kVecDim), static_cast<uint32_t>(order.size())};
    out.write(reinterpret_cast<const char*>(hdr), sizeof(hdr));
    for (size_t idx : order) {
      const MemSlot& s = g_mem[idx];
      const uint16_t len = static_cast<uint16_t>(std::strlen(s.text));
      out.write(reinterpret_cast<const char*>(&len), 2);
      out.write(s.text, len);
      out.write(reinterpret_cast<const char*>(s.vec.data()), static_cast<std::streamsize>(kVecDim * 4));
    }
    out.flush();
    if (!out.good()) { out.close(); std::remove(tmp.c_str()); return 0; }
  }
  std::remove(path);
  if (std::rename(tmp.c_str(), path) != 0) { std::remove(tmp.c_str()); return 0; }
  return 1;
}

JB_EXPORT int memory_load(const char* path) {
  if (!path) return 0;
  std::ifstream in(path, std::ios::binary);
  if (!in) return 0;
  in.seekg(0, std::ios::end);
  const std::streamoff fsz = in.tellg();
  if (fsz < 16) return 0;
  in.seekg(0, std::ios::beg);
  uint32_t hdr[4] = {0, 0, 0, 0};
  if (!rd(in, hdr, sizeof(hdr))) return 0;
  if (hdr[0] != kMemMagic || hdr[1] != 1u || hdr[2] != kVecDim || hdr[3] > kMaxMem) return 0;
  std::vector<MemSlot> loaded;
  loaded.reserve(hdr[3]);
  for (uint32_t i = 0; i < hdr[3]; ++i) {
    MemSlot s{};
    uint16_t len = 0;
    if (!rd(in, &len, 2) || len >= kMemText) return 0;
    if (!rd(in, s.text, len)) return 0;
    s.text[len] = '\0';
    if (!rd(in, s.vec.data(), kVecDim * 4)) return 0;
    for (float f : s.vec) if (!std::isfinite(f)) return 0;
    s.last_used = static_cast<uint64_t>(i) + 1;
    loaded.push_back(s);
  }
  std::lock_guard<std::mutex> lock(g_mu);
  g_mem = std::move(loaded);
  g_tick = static_cast<uint64_t>(g_mem.size());
  return 1;
}

JB_EXPORT int kb_add(const char* text) {
  if (!text) return 0;
  const std::string input(text, bounded_len(text));
  if (input.empty()) return 0;
  std::lock_guard<std::mutex> lock(g_mu);
  size_t added = 0;
  size_t start = 0;
  while (start < input.size()) {
    size_t end = input.find("\n\n", start);
    if (end == std::string::npos) end = input.size();
    size_t first = start;
    while (first < end && (input[first] == ' ' || input[first] == '\t' ||
                           input[first] == '\r' || input[first] == '\n')) ++first;
    size_t last = end;
    while (last > first && (input[last - 1] == ' ' || input[last - 1] == '\t' ||
                            input[last - 1] == '\r' || input[last - 1] == '\n')) --last;
    if (last > first) {
      if (!add_knowledge_fact(input.substr(first, last - first))) {
        return static_cast<int>(added);
      }
      ++added;
    }
    if (end == input.size()) break;
    start = end + 2;
  }
  return static_cast<int>(added);
}

JB_EXPORT int kb_save(const char* path) {
  if (!path) return 0;
  const std::string target(path);
  const std::string tmp = target + ".tmp";
  {
    std::lock_guard<std::mutex> lock(g_mu);
    std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
    if (!out) return 0;
    const uint32_t header[3] = {
      kKnowledgeMagic, 1u, static_cast<uint32_t>(g_knowledge.size())
    };
    out.write(reinterpret_cast<const char*>(header), sizeof(header));
    for (const KnowledgeFact& fact : g_knowledge) {
      const uint32_t len = static_cast<uint32_t>(fact.text.size());
      out.write(reinterpret_cast<const char*>(&len), sizeof(len));
      out.write(fact.text.data(), static_cast<std::streamsize>(fact.text.size()));
    }
    out.flush();
    if (!out.good()) { out.close(); std::remove(tmp.c_str()); return 0; }
  }
  std::remove(target.c_str());
  if (std::rename(tmp.c_str(), target.c_str()) != 0) {
    std::remove(tmp.c_str());
    return 0;
  }
  return 1;
}

JB_EXPORT int kb_load(const char* path) {
  if (!path) return 0;
  std::ifstream in(path, std::ios::binary);
  if (!in) return 0;
  in.seekg(0, std::ios::end);
  const std::streamoff file_size = in.tellg();
  if (file_size < 12) return 0;
  in.seekg(0, std::ios::beg);
  uint32_t header[3] = {};
  if (!rd(in, header, sizeof(header)) || header[0] != kKnowledgeMagic ||
      header[1] != 1u || header[2] > kMaxKnowledge) return 0;
  std::vector<std::string> loaded;
  loaded.reserve(header[2]);
  for (uint32_t i = 0; i < header[2]; ++i) {
    uint32_t len = 0;
    if (!rd(in, &len, sizeof(len)) || len == 0 || len > kKnowledgeText) return 0;
    std::string text(len, '\0');
    if (!rd(in, &text[0], len)) return 0;
    loaded.push_back(std::move(text));
  }
  if (in.peek() != std::char_traits<char>::eof()) return 0;
  std::lock_guard<std::mutex> lock(g_mu);
  g_knowledge.clear();
  g_knowledge.reserve(std::min<size_t>(loaded.size(), kMaxKnowledge));
  for (const std::string& text : loaded) {
    if (!add_knowledge_fact(text)) return 0;
  }
  rebuild_knowledge_index();
  return 1;
}

JB_EXPORT int generate_response(const char* query, const char* context_json,
                                char* out_text, int out_size) {
  if (!out_text || out_size < 2) return 0;
  out_text[0] = '\0';
  if (!query) return 0;
  std::string normalized;
  normalize_utf8(query, bounded_len(query), false, normalized);
  const std::string intent = discourse_intent(normalized);
  const std::string topic = topic_from_query(normalized);
  std::string response;

  if (intent == "chat") {
    if (normalized.find("piada") != std::string::npos) {
      response = "Por que o computador foi ao médico? Porque estava com um vírus. "
                 "Continuo à disposição, senhor.";
    } else if (normalized.find("quem e voce") != std::string::npos) {
      response = "Sou J.A.R.V.I.S., seu assistente local. Posso organizar comandos, "
                 "consultar minha base de conhecimento e explicar assuntos sem depender de serviços externos.";
    } else if (normalized.find("como voce esta") != std::string::npos) {
      response = "Todos os sistemas locais estão prontos para ajudar, senhor. "
                 "O que gostaria de fazer?";
    } else {
      response = "Olá, senhor. Estou operando localmente e pronto para ajudar.";
    }
    copy_utf8(out_text, static_cast<size_t>(out_size), response.c_str());
    return 1;
  }

  std::vector<KnowledgeHit> hits;
  std::vector<std::string> evidence;
  {
    std::lock_guard<std::mutex> lock(g_mu);
    const std::string& retrieval_query = topic.empty() ? normalized : topic;
    hits = search_knowledge(retrieval_query, intent == "study_plan" ? 6u : 5u);
    if (!hits.empty() && hits.front().score < 0.075f) hits.clear();
    if (!hits.empty()) {
      const float min_score = std::max(0.10f, hits.front().score * 0.45f);
      hits.erase(std::remove_if(hits.begin(), hits.end(),
                                [min_score](const KnowledgeHit& hit) {
                                  return hit.score < min_score;
                                }),
                 hits.end());
      const size_t max_evidence = intent == "study_plan" ? 4u : 3u;
      if (hits.size() > max_evidence) hits.resize(max_evidence);
    }
    evidence.reserve(hits.size());
    for (const KnowledgeHit& hit : hits) evidence.push_back(g_knowledge[hit.index].text);
  }
  const std::vector<std::string> context = context_texts(context_json);
  if (hits.empty() && context.empty()) {
    response = "Ainda não encontrei conteúdo confiável sobre ";
    response += topic.empty() ? "esse assunto" : topic;
    response += ". Para me ensinar, adicione documentos em "
                "memory/knowledge_docs/ ou training_inbox/ e execute o retreinamento local.";
  } else if (intent == "study_plan") {
    response = "Roteiro de estudos para ";
    response += topic.empty() ? "o tema solicitado" : topic;
    response += ":\n";
    static const char* const stages[] = {
      "Fundamentos: entenda os conceitos e a terminologia.",
      "Prática guiada: reproduza exemplos pequenos e registre dúvidas.",
      "Aplicação: construa um projeto simples usando o que aprendeu.",
      "Revisão: teste seus conhecimentos, corrija lacunas e avance gradualmente."
    };
    for (size_t i = 0; i < 4; ++i) {
      response += "Etapa ";
      response += static_cast<char>('1' + i);
      response += " — ";
      response += stages[i];
      if (i < evidence.size()) {
        response += " Referência: ";
        response += evidence[i];
      }
      response += '\n';
    }
  } else {
    if (intent == "summarize") response = "Síntese: ";
    else if (intent == "explain") {
      response = topic.empty() ? "Explicação: " : topic + " é abordado assim: ";
    } else {
      response = topic.empty() ? "Encontrei estas informações: " : "Sobre " + topic + ": ";
    }
    bool has_fact = false;
    for (const std::string& fact : evidence) {
      if (has_fact) response += " Além disso, ";
      response += fact;
      has_fact = true;
    }
    for (const std::string& item : context) {
      if (has_fact) response += " Como contexto adicional, ";
      response += item;
      has_fact = true;
    }
    if (has_fact && intent == "explain") {
      response += " Em resumo, essa é a ideia central.";
    }
  }
  if (response.empty()) {
    response = "Não há informações suficientes para responder com segurança.";
  }
  copy_utf8(out_text, static_cast<size_t>(out_size), response.c_str());
  return 1;
}

JB_EXPORT int predict_multi_intent(const char* text, char* out_json, int out_size) {
  if (!out_json || out_size < 2) return 0;
  out_json[0] = '\0';
  if (!text) return 0;
  const std::string input(text, bounded_len(text));
  std::vector<std::string> segments;
  size_t start = 0;
  while (start < input.size() && segments.size() < 12) {
    size_t end = input.size();
    size_t width = 0;
    for (const char* sep : {" e ", " depois ", " em seguida ", ","}) {
      const size_t found = input.find(sep, start);
      if (found != std::string::npos && found < end) {
        end = found;
        width = std::strlen(sep);
      }
    }
    const size_t first = input.find_first_not_of(" \t\r\n", start);
    if (first != std::string::npos && first < end) {
      size_t last = end;
      while (last > first && (input[last - 1] == ' ' || input[last - 1] == '\t' ||
                               input[last - 1] == '\r' || input[last - 1] == '\n')) --last;
      if (last > first) segments.push_back(input.substr(first, last - first));
    }
    if (end == input.size()) break;
    start = end + width;
  }
  std::string json = "{\"intents\":[";
  bool first_item = true;
  for (const std::string& segment : segments) {
    char label[256] = {};
    char entities[512] = {};
    const float confidence = predict_intent(segment.c_str(), label, sizeof(label));
    extract_entities_json(segment.c_str(), entities, sizeof(entities));
    if (!first_item) json.push_back(',');
    first_item = false;
    json += "{\"text\":\"";
    json_escape(json, segment);
    json += "\",\"intent\":\"";
    json_escape(json, label);
    json += "\",\"confidence\":";
    char score[32] = {};
    std::snprintf(score, sizeof(score), "%.6f", static_cast<double>(confidence));
    json += score;
    json += ",\"entities\":";
    json += entities[0] ? entities : "{}";
    json.push_back('}');
  }
  json += "]}";
  if (json.size() >= static_cast<size_t>(out_size)) {
    copy_utf8(out_json, static_cast<size_t>(out_size), "{\"intents\":[]}");
    return 0;
  }
  copy_utf8(out_json, static_cast<size_t>(out_size), json.c_str());
  return static_cast<int>(segments.size());
}

JB_EXPORT int is_loaded() {
  std::lock_guard<std::mutex> lock(g_mu);
  return g_model.loaded ? 1 : 0;
}

JB_EXPORT unsigned long long infer_count() {
  return static_cast<unsigned long long>(g_infer_count.load());
}

JB_EXPORT unsigned long long anomaly_alert_count() {
  return static_cast<unsigned long long>(g_anomaly_alerts.load());
}

JB_EXPORT int brain_stats(char* out_json, int out_size) {
  if (!out_json || out_size < 16) return 0;
  std::lock_guard<std::mutex> lock(g_mu);
  std::snprintf(out_json, static_cast<size_t>(out_size),
    "{\"loaded\":%d,\"version\":%u,\"vocab\":%d,\"classes\":%d,\"hidden\":%d,\"idf\":%d,"
    "\"mem_slots\":%u,\"mem_capacity\":%u,\"infer\":%llu,\"anomaly_alerts\":%llu}",
    g_model.loaded ? 1 : 0, static_cast<unsigned>(g_model.version),
    g_model.vocab_size, g_model.num_classes, g_model.hidden, g_model.has_idf ? 1 : 0,
    static_cast<unsigned>(g_mem.size()), static_cast<unsigned>(kMaxMem),
    static_cast<unsigned long long>(g_infer_count.load()),
    static_cast<unsigned long long>(g_anomaly_alerts.load()));
  return 1;
}