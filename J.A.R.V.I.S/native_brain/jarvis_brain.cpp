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
#include <mutex>
#include <string>
#include <unordered_map>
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

std::mutex g_mu;
Model g_model;
Scratch g_tok;
std::vector<MemSlot> g_mem;
uint64_t g_tick = 0;
Ewma g_ew[4];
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
    const bool has_next = (i + 1 < n);
    const unsigned char c2 = has_next ? static_cast<unsigned char>(s[i + 1]) : 0;
    const bool cont = has_next && (c2 & 0xC0u) == 0x80u;
    if (c == 0xC3 && cont) {
      uint32_t cp = 0xC0u | (c2 & 0x3Fu);
      if (cp <= 0xDE && cp != 0xD7) cp += 0x20;
      const char b = latin_base(cp);
      out.push_back(b ? b : ' ');
      i += 2;
      continue;
    }
    if (cont && (c == 0xCC || (c == 0xCD && c2 <= 0xAF))) { // combining marks
      i += 2;
      continue;
    }
    if (keep_sym && c == 0xC2 && cont && (c2 == 0xB0 || c2 == 0xBA)) {
      out.append(" grau ");
      i += 2;
      continue;
    }
    size_t len = 1;
    if (c >= 0xF0) len = 4;
    else if (c >= 0xE0) len = 3;
    else if (c >= 0xC0) len = 2;
    out.push_back(' ');
    i += std::min(len, n - i);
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

  if (ver >= 3) {
    m.idf.resize(static_cast<size_t>(V));
    if (!rd(in, m.idf.data(), m.idf.size() * 4) || !all_finite(m.idf)) return false;
    for (float& f : m.idf) f = std::min(std::max(f, 0.f), 100.f);
    m.has_idf = true;
  }

  m.ae_W1.assign(32, 0.1f); m.ae_b1.assign(4, 0.f);
  m.ae_W2.assign(32, 0.1f); m.ae_b2.assign(8, 0.f);
  m.ae_threshold = 0.35f;
  if (ver >= 2) {
    const uint64_t rem = remaining();
    if (rem > 0) {
      if (rem < kAeFloats * 4) return false;
      float thr = 0.f;
      if (!rd(in, m.ae_W1.data(), 32 * 4) || !rd(in, m.ae_b1.data(), 4 * 4) ||
          !rd(in, m.ae_W2.data(), 32 * 4) || !rd(in, m.ae_b2.data(), 8 * 4) ||
          !rd(in, &thr, 4)) return false;
      if (!all_finite(m.ae_W1) || !all_finite(m.ae_b1) || !all_finite(m.ae_W2) ||
          !all_finite(m.ae_b2) || !std::isfinite(thr) || !(thr > 0.f)) return false;
      m.ae_threshold = std::min(std::max(thr, 0.01f), 10.f);
    }
  }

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
  std::string js = "{";
  bool first = true;
  if (!room.empty()) append_kv(js, first, "room", room);
  if (!app.empty()) append_kv(js, first, "app", app);
  if (!number.empty()) append_kv(js, first, "number", number);
  if (!pct.empty()) append_kv(js, first, "percentage", pct);
  if (!temp.empty()) append_kv(js, first, "temperature_c", temp);
  if (!dmin.empty()) append_kv(js, first, "delay_min", dmin);
  if (!dsec.empty()) append_kv(js, first, "delay_sec", dsec);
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
    for (int32_t i : ws.nz) s += row[i] * ws.x[static_cast<size_t>(i)];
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
    sanitize(net_in, 0.f, 10.f), sanitize(net_out, 0.f, 10.f),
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