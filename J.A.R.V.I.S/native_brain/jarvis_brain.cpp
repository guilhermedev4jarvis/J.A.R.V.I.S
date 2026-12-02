// jarvis_brain.cpp — Jarvis native cortex (C++17, zero external deps)
// Intent MLP (BoW/TF-IDF + bigrams + fuzzy char-3gram), calibrated OOD, multi-slot NER,
// AE + EWMA anomaly detector, dynamic persistent vector memory (LRU).
// Build: g++ -O3 -std=c++17 -shared -o jarvis_brain.dll jarvis_brain.cpp -static-libgcc -static-libstdc++
//        cl /O2 /std:c++17 /EHsc /LD jarvis_brain.cpp /Fe:jarvis_brain.dll
#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <fstream>
#include <limits>
#include <map>
#include <mutex>
#include <numeric>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

#if defined(_WIN32)
#  define JB_EXPORT extern "C" __declspec(dllexport)
#else
#  define JB_EXPORT extern "C" __attribute__((visibility("default")))
#endif

namespace {

namespace jb::math {

float dot(const float* a, const float* b, size_t size) {
  float result = 0.f;
  for (size_t i = 0; i < size; ++i) result += a[i] * b[i];
  return result;
}

float l2_norm(const float* values, size_t size) {
  return std::sqrt(std::max(0.f, dot(values, values, size)));
}

float cosine(const float* a, const float* b, size_t size) {
  const float denominator = l2_norm(a, size) * l2_norm(b, size);
  return denominator > 1e-12f ? dot(a, b, size) / denominator : 0.f;
}

bool softmax(const float* logits, size_t size, float* probabilities) {
  if (!logits || !probabilities || size == 0) return false;
  float maximum = -std::numeric_limits<float>::infinity();
  for (size_t i = 0; i < size; ++i) {
    if (!std::isfinite(logits[i])) return false;
    maximum = std::max(maximum, logits[i]);
  }
  float sum = 0.f;
  for (size_t i = 0; i < size; ++i) {
    probabilities[i] = std::exp(logits[i] - maximum);
    sum += probabilities[i];
  }
  if (!(sum > 1e-20f) || !std::isfinite(sum)) return false;
  for (size_t i = 0; i < size; ++i) probabilities[i] /= sum;
  return true;
}

float shannon_entropy(const float* probabilities, size_t size) {
  float entropy = 0.f;
  for (size_t i = 0; i < size; ++i) {
    const float p = probabilities[i];
    if (p > 1e-12f && std::isfinite(p)) entropy -= p * std::log(p);
  }
  return entropy;
}

class ExpressionParser {
 public:
  explicit ExpressionParser(const std::string& input) : input_(input) {}

  bool evaluate(double& value) {
    position_ = 0;
    valid_ = true;
    value = expression();
    skip_spaces();
    return valid_ && position_ == input_.size() && std::isfinite(value);
  }

 private:
  const std::string& input_;
  size_t position_ = 0;
  bool valid_ = true;

  void skip_spaces() {
    while (position_ < input_.size() && input_[position_] == ' ') ++position_;
  }

  bool consume(char token) {
    skip_spaces();
    if (position_ < input_.size() && input_[position_] == token) {
      ++position_;
      return true;
    }
    return false;
  }

  double expression() {
    double value = term();
    for (;;) {
      if (consume('+')) value += term();
      else if (consume('-')) value -= term();
      else break;
      if (!std::isfinite(value)) valid_ = false;
    }
    return value;
  }

  double term() {
    double value = power();
    for (;;) {
      if (consume('*')) value *= power();
      else if (consume('/')) {
        const double divisor = power();
        if (std::fabs(divisor) < 1e-15) {
          valid_ = false;
          return 0.0;
        }
        value /= divisor;
      } else break;
      if (!std::isfinite(value)) valid_ = false;
    }
    return value;
  }

  double power() {
    double base = unary();
    if (consume('^')) base = std::pow(base, power());
    if (!std::isfinite(base)) valid_ = false;
    return base;
  }

  double unary() {
    if (consume('+')) return unary();
    if (consume('-')) return -unary();
    return primary();
  }

  double primary() {
    skip_spaces();
    if (consume('(')) {
      const double value = expression();
      if (!consume(')')) valid_ = false;
      return value;
    }
    if (position_ >= input_.size()) {
      valid_ = false;
      return 0.0;
    }
    char* end = nullptr;
    const char* begin = input_.c_str() + position_;
    const double value = std::strtod(begin, &end);
    if (end == begin) {
      valid_ = false;
      return 0.0;
    }
    position_ += static_cast<size_t>(end - begin);
    return value;
  }
};

void replace_all(std::string& text, const std::string& from,
                 const std::string& to) {
  size_t position = 0;
  while ((position = text.find(from, position)) != std::string::npos) {
    text.replace(position, from.size(), to);
    position += to.size();
  }
}

std::string trim(std::string text) {
  const size_t first = text.find_first_not_of(' ');
  if (first == std::string::npos) return {};
  const size_t last = text.find_last_not_of(' ');
  return text.substr(first, last - first + 1);
}

bool evaluate_expression(const std::string& natural_text, double& result) {
  std::string expression = natural_text;
  for (const std::string prefix : {
           "quanto e ", "calcule ", "calcular ", "resolva ", "qual e "}) {
    if (expression.compare(0, prefix.size(), prefix) == 0) {
      expression.erase(0, prefix.size());
      break;
    }
  }
  replace_all(expression, " multiplicado por ", "*");
  replace_all(expression, " vezes ", "*");
  replace_all(expression, " dividido por ", "/");
  replace_all(expression, " por cento de ", "% de ");
  replace_all(expression, " mais ", "+");
  replace_all(expression, " menos ", "-");
  replace_all(expression, " elevado a ", "^");

  const std::string sqrt_phrase = "raiz quadrada de ";
  if (expression.compare(0, sqrt_phrase.size(), sqrt_phrase) == 0) {
    ExpressionParser parser(expression.substr(sqrt_phrase.size()));
    double radicand = 0.0;
    if (!parser.evaluate(radicand) || radicand < 0.0) return false;
    result = std::sqrt(radicand);
    return std::isfinite(result);
  }

  const size_t percent = expression.find("% de ");
  if (percent != std::string::npos) {
    ExpressionParser numerator_parser(trim(expression.substr(0, percent)));
    ExpressionParser denominator_parser(expression.substr(percent + 5));
    double numerator = 0.0;
    double base = 0.0;
    if (!numerator_parser.evaluate(numerator) ||
        !denominator_parser.evaluate(base)) return false;
    result = numerator * base / 100.0;
    return std::isfinite(result);
  }

  for (const std::string prefix : {
           "quanto e ", "calcule ", "calcular ", "resolva ", "qual e "}) {
    replace_all(expression, prefix, "");
  }
  expression = trim(expression);
  if (expression.empty()) return false;
  ExpressionParser parser(expression);
  return parser.evaluate(result);
}

}  // namespace jb::math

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
  uint64_t created_at;
};

struct Ewma {
  float mean = 0.f, var = 0.f;
  uint32_t n = 0;
};

struct KnowledgeFact {
  std::string text;
  std::vector<std::string> tokens;
  std::vector<std::string> concepts;
  std::vector<std::string> concept_labels;
  std::unordered_map<std::string, uint16_t> frequencies;
  std::array<float, kVecDim> embedding{};
};

std::mutex g_mu;
Model g_model;
Scratch g_tok;
std::vector<MemSlot> g_mem;
std::vector<KnowledgeFact> g_knowledge;
std::unordered_map<std::string, size_t> g_knowledge_df;
std::unordered_map<std::string, std::unordered_map<std::string, uint32_t>>
    g_knowledge_graph;
std::unordered_map<std::string, std::string> g_knowledge_concept_labels;
std::unordered_map<std::string, std::unordered_set<std::string>>
    g_knowledge_trigram_terms;
double g_knowledge_avgdl = 0.0;
uint64_t g_tick = 0;
std::array<Ewma, 8> g_ew{};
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

bool atomic_replace_file(const std::string& temporary,
                        const std::string& target) {
#ifdef _WIN32
  const int temporary_length = MultiByteToWideChar(
      CP_UTF8, 0, temporary.c_str(), -1, nullptr, 0);
  const int target_length = MultiByteToWideChar(
      CP_UTF8, 0, target.c_str(), -1, nullptr, 0);
  if (temporary_length <= 0 || target_length <= 0) return false;
  std::vector<wchar_t> temporary_wide(static_cast<size_t>(temporary_length));
  std::vector<wchar_t> target_wide(static_cast<size_t>(target_length));
  if (!MultiByteToWideChar(CP_UTF8, 0, temporary.c_str(), -1,
                           temporary_wide.data(), temporary_length) ||
      !MultiByteToWideChar(CP_UTF8, 0, target.c_str(), -1,
                           target_wide.data(), target_length)) return false;
  return MoveFileExW(temporary_wide.data(), target_wide.data(),
                     MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH) != 0;
#else
  return std::rename(temporary.c_str(), target.c_str()) == 0;
#endif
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

// UTF-8 -> ascii minusculo sem acentos. keep_sym também preserva operadores matemáticos.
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
      } else if (keep_sym &&
                 (ch == '+' || ch == '-' || ch == '*' || ch == '/' ||
                  ch == '^' || ch == '(' || ch == ')')) {
        out.push_back(ch);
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

namespace jb::nlp {

void normalize(const char* text, size_t length, bool keep_symbols,
               std::string& output) {
  normalize_utf8(text, length, keep_symbols, output);
}

std::string stem(std::string token) {
  const auto remove_suffix = [&token](const char* suffix, size_t minimum) {
    const size_t length = std::strlen(suffix);
    if (token.size() > length + minimum &&
        token.compare(token.size() - length, length, suffix) == 0) {
      token.resize(token.size() - length);
      return true;
    }
    return false;
  };
  if (remove_suffix("ando", 3) || remove_suffix("endo", 3) ||
      remove_suffix("indo", 3) || remove_suffix("mente", 3)) {
    return token;
  }
  if (token.size() > 7 && token.compare(token.size() - 5, 5, "coes") == 0) {
    token.replace(token.size() - 5, 5, "cao");
    return token;
  }
  for (const auto& plural : {std::pair<const char*, const char*>{"ais", "al"},
                             {"eis", "el"}, {"ois", "ol"}, {"uis", "ul"}}) {
    const size_t plural_size = std::strlen(plural.first);
    if (token.size() > plural_size + 2 &&
        token.compare(token.size() - plural_size, plural_size, plural.first) == 0) {
      token.replace(token.size() - plural_size, plural_size, plural.second);
      return token;
    }
  }
  for (const char* ending : {"zes", "res", "ses", "tes", "les", "mes", "nes"}) {
    const size_t ending_size = std::strlen(ending);
    if (token.size() > ending_size + 2 &&
        token.compare(token.size() - ending_size, ending_size, ending) == 0) {
      token.resize(token.size() - 2);
      return token;
    }
  }
  remove_suffix("s", 3);
  return token;
}

size_t damerau_levenshtein(const std::string& left,
                           const std::string& right) {
  if (left.size() > 64 || right.size() > 64) return 65;
  std::array<std::array<size_t, 65>, 65> distance{};
  for (size_t i = 0; i <= left.size(); ++i) distance[i][0] = i;
  for (size_t j = 0; j <= right.size(); ++j) distance[0][j] = j;
  for (size_t i = 1; i <= left.size(); ++i) {
    for (size_t j = 1; j <= right.size(); ++j) {
      const size_t substitution = left[i - 1] == right[j - 1] ? 0u : 1u;
      distance[i][j] = std::min({
          distance[i - 1][j] + 1,
          distance[i][j - 1] + 1,
          distance[i - 1][j - 1] + substitution,
      });
      if (i > 1 && j > 1 && left[i - 1] == right[j - 2] &&
          left[i - 2] == right[j - 1]) {
        distance[i][j] = std::min(distance[i][j],
                                  distance[i - 2][j - 2] + 1);
      }
    }
  }
  return distance[left.size()][right.size()];
}

std::vector<std::string> trigrams(const std::string& token) {
  std::vector<std::string> result;
  const std::string padded = "^" + token + "$";
  if (padded.size() < 3) return result;
  result.reserve(padded.size() - 2);
  for (size_t i = 0; i + 2 < padded.size(); ++i) {
    result.emplace_back(padded, i, 3);
  }
  return result;
}

}  // namespace jb::nlp

bool is_stop(const char* p, size_t n) {
  for (const char* s : kStops) {
    if (std::strlen(s) == n && std::memcmp(s, p, n) == 0) return true;
  }
  return false;
}

bool is_generic_topic_term(const std::string& token) {
  static const std::unordered_set<std::string> generic = {
    "faz", "fazer", "faco", "abra", "abrir", "abre", "crie", "criar",
    "diga", "mostra", "explique", "como", "qual", "quais", "sobre",
    "tudo", "bem", "diferenca"
  };
  return generic.find(token) != generic.end();
}

bool is_graph_noise(const std::string& token) {
  static const std::unordered_set<std::string> noise = {
    "enquanto", "programa", "sistema", "sistemas", "conceito", "conceitos",
    "projeto", "projet", "dados", "informacao", "informacoes", "pode",
    "podem", "tambem", "usando", "execu", "metodo", "forma", "resultado",
    "resultados", "base", "local", "entre", "camada", "area", "parte",
    "exemplo", "exemplos", "texto", "termo", "termos", "processo",
    "processos", "recurso", "recursos", "funcao", "funcoes", "aplicacao",
    "aplicacoes", "computacao", "linguagem", "linguagens", "utiliza",
    "permite", "inclui", "incluem", "cada", "quando", "onde", "sobre"
  };
  return noise.find(token) != noise.end() || is_stop(token.data(), token.size());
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
  jb::nlp::normalize(text, bounded_len(text), true, n);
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
  double math_value = 0.0;
  const bool has_math_expression =
      jb::math::evaluate_expression(n, math_value);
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
  if (!topic.empty() && !has_math_expression) append_kv(js, first, "topic", topic);
  if (!url.empty()) append_kv(js, first, "url", url);
  if (!file_ext.empty()) append_kv(js, first, "file_ext", file_ext);
  if (!direction.empty()) append_kv(js, first, "direction", direction);
  if (has_math_expression) {
    char result[64] = {};
    std::snprintf(result, sizeof(result), "%.12g", math_value);
    append_kv(js, first, "math_expression", n);
    append_kv(js, first, "math_result", result);
  }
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

float cosine(const float* a, const float* b);

namespace jb::mem {

float temporal_factor(uint64_t created_at) {
  const uint64_t now = static_cast<uint64_t>(std::max<std::time_t>(0, std::time(nullptr)));
  const uint64_t age = now > created_at ? now - created_at : 0;
  constexpr double half_life_seconds = 180.0 * 24.0 * 60.0 * 60.0;
  return static_cast<float>(std::exp(
      -0.6931471805599453 * static_cast<double>(age) / half_life_seconds));
}

bool semantic_duplicate(const float* left, const float* right) {
  return cosine(left, right) >= 0.94f;
}

}  // namespace jb::mem

float cosine(const float* a, const float* b) {
  return jb::math::cosine(a, b, kVecDim);
}

namespace jb::telemetry {

float anomaly_score(const Model& model, const float* normalized_values,
                    std::array<Ewma, 8>& channels) {
  const float threshold = model.ae_threshold;
  const float reconstruction = ae_error(model, normalized_values);
  float z_max = 0.f;
  for (size_t channel = 0; channel < channels.size(); ++channel) {
    z_max = std::max(z_max, ewma_z(channels[channel], normalized_values[channel]));
  }
  const float adaptive = threshold * std::max(0.f, z_max - 2.f) / 2.f;
  const float combined = std::sqrt(reconstruction * reconstruction +
                                   adaptive * adaptive);
  return std::isfinite(combined) ? combined : 0.f;
}

}  // namespace jb::telemetry

void prepare_knowledge_fact(KnowledgeFact& fact, Scratch& scratch) {
  normalize_utf8(fact.text.data(), fact.text.size(), false, scratch.norm);
  tokenize_norm(scratch.norm, scratch);
  fact.tokens.assign(scratch.toks.begin(),
                     scratch.toks.begin() +
                         static_cast<std::ptrdiff_t>(scratch.ntok));
  fact.frequencies.clear();
  fact.concepts.clear();
  fact.concept_labels.clear();
  std::unordered_set<std::string> seen;
  for (const std::string& token : fact.tokens) {
    const std::string stemmed = jb::nlp::stem(token);
    if (stemmed.size() < 2 || is_generic_topic_term(stemmed)) continue;
    uint16_t& count = fact.frequencies[stemmed];
    if (count < std::numeric_limits<uint16_t>::max()) ++count;
    if (stemmed.size() >= 4 && !is_graph_noise(stemmed) &&
        seen.insert(stemmed).second &&
        fact.concepts.size() < 12) {
      fact.concepts.push_back(stemmed);
        fact.concept_labels.push_back(token);
    }
  }
  hash_embed(scratch, fact.embedding.data());
}

namespace jb::kg {

void index_fact(const KnowledgeFact& fact) {
  for (size_t i = 0; i < fact.concepts.size(); ++i) {
    const std::string& term = fact.concepts[i];
    if (g_knowledge_concept_labels.find(term) ==
        g_knowledge_concept_labels.end()) {
      g_knowledge_concept_labels.emplace(term, fact.concept_labels[i]);
    }
    for (const std::string& gram : jb::nlp::trigrams(term)) {
      g_knowledge_trigram_terms[gram].insert(term);
    }
  }
  for (size_t i = 0; i < fact.concepts.size(); ++i) {
    for (size_t j = i + 1; j < fact.concepts.size(); ++j) {
      ++g_knowledge_graph[fact.concepts[i]][fact.concepts[j]];
      ++g_knowledge_graph[fact.concepts[j]][fact.concepts[i]];
    }
  }
}

std::vector<std::string> related_concepts(
    const KnowledgeFact& fact,
    const std::unordered_set<std::string>& excluded,
    size_t limit) {
  std::unordered_map<std::string, uint32_t> weights;
  std::vector<std::string> frontier;
  for (const std::string& term : fact.concepts) {
    if (excluded.find(term) != excluded.end()) frontier.push_back(term);
  }
  if (frontier.empty()) frontier = fact.concepts;
  std::unordered_set<std::string> visited(frontier.begin(), frontier.end());
  for (unsigned depth = 1; depth <= 2; ++depth) {
    std::vector<std::string> next;
    for (const std::string& node : frontier) {
      const auto adjacent = g_knowledge_graph.find(node);
      if (adjacent == g_knowledge_graph.end()) continue;
      for (const auto& edge : adjacent->second) {
        if (visited.insert(edge.first).second) {
          next.push_back(edge.first);
          weights[edge.first] += edge.second * (depth == 1 ? 2u : 1u);
        }
      }
    }
    frontier = std::move(next);
  }
  std::vector<std::pair<std::string, uint32_t>> ranked;
  for (const auto& item : weights) {
    if (excluded.find(item.first) == excluded.end()) ranked.push_back(item);
  }
  std::sort(ranked.begin(), ranked.end(),
            [](const auto& left, const auto& right) {
              if (left.second != right.second) return left.second > right.second;
              return left.first < right.first;
            });
  std::vector<std::string> result;
  for (const auto& item : ranked) {
    if (item.second < 2u) continue;
    if (result.size() >= limit) break;
    const auto label = g_knowledge_concept_labels.find(item.first);
    result.push_back(label == g_knowledge_concept_labels.end()
                         ? item.first
                         : label->second);
  }
  return result;
}

}  // namespace jb::kg

bool has_significant_match(const KnowledgeFact& fact,
                           const std::vector<std::string>& terms) {
  if (terms.empty()) return false;
  size_t matched_terms = 0;
  for (const std::string& term : terms) {
    const std::string stemmed = jb::nlp::stem(term);
    bool matched = fact.frequencies.find(stemmed) != fact.frequencies.end();
    for (const auto& item : fact.frequencies) {
      if (matched) break;
      const size_t larger = std::max(stemmed.size(), item.first.size());
      const size_t smaller = std::min(stemmed.size(), item.first.size());
      if (larger - smaller <= 1 &&
          jb::nlp::damerau_levenshtein(stemmed, item.first) <= 1) {
        matched = true;
      }
    }
    if (matched) ++matched_terms;
  }
  return matched_terms == terms.size();
}

void rebuild_knowledge_index() {
  g_knowledge_df.clear();
  g_knowledge_graph.clear();
  g_knowledge_concept_labels.clear();
  g_knowledge_trigram_terms.clear();
  g_knowledge_avgdl = 0.0;
  for (size_t index = 0; index < g_knowledge.size(); ++index) {
    KnowledgeFact& fact = g_knowledge[index];
    Scratch sc;
    prepare_knowledge_fact(fact, sc);
    for (const auto& item : fact.frequencies) ++g_knowledge_df[item.first];
    g_knowledge_avgdl += static_cast<double>(fact.tokens.size());
    jb::kg::index_fact(fact);
  }
  if (!g_knowledge.empty()) g_knowledge_avgdl /= static_cast<double>(g_knowledge.size());
}

bool add_knowledge_fact(const std::string& text) {
  if (text.empty() || text.size() > kKnowledgeText || g_knowledge.size() >= kMaxKnowledge) return false;
  if (std::any_of(g_knowledge.begin(), g_knowledge.end(),
                  [&](const KnowledgeFact& item) { return item.text == text; })) return true;
  Scratch sc;
  KnowledgeFact fact;
  fact.text = text;
  prepare_knowledge_fact(fact, sc);
  if (fact.tokens.empty()) return false;
  for (const auto& item : fact.frequencies) ++g_knowledge_df[item.first];
  g_knowledge_avgdl =
      (g_knowledge_avgdl * static_cast<double>(g_knowledge.size()) +
       static_cast<double>(fact.tokens.size())) /
      static_cast<double>(g_knowledge.size() + 1);
  jb::kg::index_fact(fact);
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
  size_t kept = 0;
  for (size_t i = 0; i < sc.ntok; ++i) {
    if (is_generic_topic_term(sc.toks[i])) continue;
    if (kept != i) sc.toks[kept] = std::move(sc.toks[i]);
    ++kept;
  }
  sc.ntok = kept;
  if (sc.ntok == 0) return hits;
  std::array<float, kVecDim> query_embedding{};
  hash_embed(sc, query_embedding.data());
  std::unordered_set<std::string> terms;
  std::vector<std::string> original_terms;
  for (size_t i = 0; i < sc.ntok; ++i) {
    const std::string token = jb::nlp::stem(sc.toks[i]);
    terms.insert(token);
    original_terms.push_back(token);
    if (token.size() < 4) continue;
    std::unordered_set<std::string> candidates;
    for (const std::string& gram : jb::nlp::trigrams(token)) {
      const auto found = g_knowledge_trigram_terms.find(gram);
      if (found != g_knowledge_trigram_terms.end()) {
        candidates.insert(found->second.begin(), found->second.end());
      }
    }
    for (const std::string& candidate : candidates) {
      const size_t larger = std::max(token.size(), candidate.size());
      const size_t smaller = std::min(token.size(), candidate.size());
      if (larger - smaller <= 1 &&
          jb::nlp::damerau_levenshtein(token, candidate) <= 1) {
        terms.insert(candidate);
      }
    }
  }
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
    const bool exact_prefix =
        sc.ntok <= fact.tokens.size() &&
        std::equal(sc.toks.begin(),
                   sc.toks.begin() + static_cast<std::ptrdiff_t>(sc.ntok),
                   fact.tokens.begin());
    const float score = std::min(1.f, 0.72f * lexical + 0.28f * semantic +
                                      (exact_prefix ? 0.25f : 0.f));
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

namespace jb::nlg {

bool comparison_topics(const std::string& query, std::string& left,
                       std::string& right) {
  size_t start = query.find("diferenca entre ");
  size_t separator = std::string::npos;
  size_t width = 0;
  if (start != std::string::npos) {
    start += std::strlen("diferenca entre ");
    separator = query.find(" e ", start);
    width = 3;
  } else {
    start = 0;
    for (const std::string marker : {" versus ", " vs "}) {
      const size_t found = query.find(marker);
      if (found != std::string::npos &&
          (separator == std::string::npos || found < separator)) {
        separator = found;
        width = marker.size();
      }
    }
  }
  if (separator == std::string::npos) return false;
  left = query.substr(start, separator - start);
  right = query.substr(separator + width);
  const size_t right_end = right.find_first_of("?");
  if (right_end != std::string::npos) right.resize(right_end);
  left = jb::math::trim(left);
  right = jb::math::trim(right);
  return !left.empty() && !right.empty();
}

std::string remove_repeated_heading(const std::string& fact,
                                    const std::string& topic) {
  Scratch topic_scratch;
  normalize_utf8(topic.data(), topic.size(), false, topic_scratch.norm);
  tokenize_norm(topic_scratch.norm, topic_scratch);
  if (topic_scratch.ntok == 0) return fact;

  size_t position = 0;
  while (position < fact.size() &&
         std::isspace(static_cast<unsigned char>(fact[position]))) ++position;
  const size_t article_start = position;
  while (position < fact.size() &&
         !std::isspace(static_cast<unsigned char>(fact[position]))) ++position;
  std::string first_word;
  normalize_utf8(fact.data() + article_start, position - article_start,
                 false, first_word);
  if (first_word == "o" || first_word == "a" || first_word == "os" ||
      first_word == "as" || first_word == "um" || first_word == "uma") {
    while (position < fact.size() &&
           std::isspace(static_cast<unsigned char>(fact[position]))) ++position;
  } else {
    position = article_start;
  }
  size_t words = 0;
  while (position < fact.size() && words < topic_scratch.ntok) {
    while (position < fact.size() &&
           std::isspace(static_cast<unsigned char>(fact[position]))) ++position;
    const size_t begin = position;
    while (position < fact.size() &&
           !std::isspace(static_cast<unsigned char>(fact[position]))) ++position;
    if (begin == position) break;
    std::string token;
    normalize_utf8(fact.data() + begin, position - begin, false, token);
    Scratch token_scratch;
    tokenize_norm(token, token_scratch);
    if (token_scratch.ntok == 0 ||
        jb::nlp::stem(token_scratch.toks[0]) !=
            jb::nlp::stem(topic_scratch.toks[words])) return fact;
    ++words;
  }
  if (words != topic_scratch.ntok) return fact;

  while (position < fact.size() &&
         (std::isspace(static_cast<unsigned char>(fact[position])) ||
          fact[position] == ':' || fact[position] == '-' ||
          fact[position] == ',' || fact[position] == ';')) ++position;
  for (const char* copula : {"é ", "e ", "são ", "sao ", "significa "}) {
    const size_t length = std::strlen(copula);
    if (fact.compare(position, length, copula) == 0) {
      position += length;
      break;
    }
  }
  return position < fact.size() ? fact.substr(position) : fact;
}

std::string no_data_response(const std::string& topic) {
  std::string response = "Não encontrei dados confiáveis sobre ";
  response += topic.empty() ? "esse assunto" : topic;
  response += " na base local. Para me ensinar, adicione documentos em "
              "memory/knowledge_docs/ ou training_inbox/ e execute o retreinamento local.";
  return response;
}

}  // namespace jb::nlg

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
  if (normalized.find("diferenca entre ") != std::string::npos ||
      normalized.find(" versus ") != std::string::npos ||
      normalized.find(" vs ") != std::string::npos) return "compare";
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
    "falar", "diga", "defina", "qual", "quais", "porque",
    "faz", "fazer", "faco", "abra", "abrir", "abre", "crie", "criar",
    "mostra", "tudo", "bem"
  };
  Scratch sc;
  normalize_utf8(normalized.data(), normalized.size(), false, sc.norm);
  tokenize_norm(sc.norm, sc);
  std::string topic;
  for (size_t i = 0; i < sc.ntok; ++i) {
    const std::string& token = sc.toks[i];
    if (remove.find(token) != remove.end() || is_generic_topic_term(token)) continue;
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
  for (size_t k = 0; k < C; ++k) {
    float s = m.b2[k];
    const float* row = &m.W2[k * H];
    for (size_t j = 0; j < H; ++j) s += row[j] * ws.h[j];
    s /= kTemperature;
    if (!std::isfinite(s)) { finite = false; break; }
    ws.probs[k] = s;
  }
  if (!finite || !jb::math::softmax(ws.probs.data(), C, ws.probs.data())) return 0.f;
  size_t best = 0;
  for (size_t k = 0; k < C; ++k) {
    if (ws.probs[k] > ws.probs[best]) best = k;
  }
  float hn = 0.f;
  if (C > 1) {
    hn = jb::math::shannon_entropy(ws.probs.data(), C) /
         std::log(static_cast<float>(C));
  }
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
  const float score = jb::telemetry::anomaly_score(g_model, x, g_ew);
  if (score > g_model.ae_threshold) g_anomaly_alerts.fetch_add(1);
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
  s.created_at = static_cast<uint64_t>(
      std::max<std::time_t>(0, std::time(nullptr)));
  for (MemSlot& e : g_mem) {
    if (std::strcmp(e.text, s.text) == 0 ||
        jb::mem::semantic_duplicate(e.vec.data(), s.vec.data())) {
      e = s;
      return 1;
    }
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
    const float c = cosine(q, g_mem[i].vec.data()) *
                    jb::mem::temporal_factor(g_mem[i].created_at);
    if (c > best) { best = c; bi = i; }
  }
  if (bi >= g_mem.size()) return 0.f;
  g_mem[bi].last_used = ++g_tick;
  copy_utf8(out_text, static_cast<size_t>(out_size), g_mem[bi].text);
  return best;
}

JB_EXPORT int memory_search_topk(const char* query, int k, char* out_json,
                                 int out_size) {
  if (!out_json || out_size < 3) return 0;
  out_json[0] = '\0';
  if (!query || k <= 0) return 0;
  std::lock_guard<std::mutex> lock(g_mu);
  if (g_mem.empty()) {
    copy_utf8(out_json, static_cast<size_t>(out_size), "{\"memories\":[]}");
    return 0;
  }
  tokenize_text(query, g_tok);
  float query_vector[kVecDim];
  if (!hash_embed(g_tok, query_vector)) {
    copy_utf8(out_json, static_cast<size_t>(out_size), "{\"memories\":[]}");
    return 0;
  }
  struct RankedMemory {
    size_t index;
    float score;
  };
  std::vector<RankedMemory> ranked;
  ranked.reserve(g_mem.size());
  for (size_t i = 0; i < g_mem.size(); ++i) {
    const float score = cosine(query_vector, g_mem[i].vec.data()) *
                        jb::mem::temporal_factor(g_mem[i].created_at);
    ranked.push_back({i, score});
  }
  std::sort(ranked.begin(), ranked.end(),
            [](const RankedMemory& left, const RankedMemory& right) {
              return left.score > right.score;
            });
  const size_t count = std::min(static_cast<size_t>(k), ranked.size());
  std::string json = "{\"memories\":[";
  for (size_t i = 0; i < count; ++i) {
    if (i != 0) json.push_back(',');
    json += "{\"text\":\"";
    json_escape(json, g_mem[ranked[i].index].text);
    char score[48] = {};
    std::snprintf(score, sizeof(score), "\",\"score\":%.6f}",
                  static_cast<double>(ranked[i].score));
    json += score;
    g_mem[ranked[i].index].last_used = ++g_tick;
  }
  json += "]}";
  if (json.size() >= static_cast<size_t>(out_size)) {
    copy_utf8(out_json, static_cast<size_t>(out_size), "{\"memories\":[]}");
    return 0;
  }
  copy_utf8(out_json, static_cast<size_t>(out_size), json.c_str());
  return static_cast<int>(count);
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
    const uint32_t hdr[4] = {kMemMagic, 2u, static_cast<uint32_t>(kVecDim), static_cast<uint32_t>(order.size())};
    out.write(reinterpret_cast<const char*>(hdr), sizeof(hdr));
    for (size_t idx : order) {
      const MemSlot& s = g_mem[idx];
      const uint16_t len = static_cast<uint16_t>(std::strlen(s.text));
      out.write(reinterpret_cast<const char*>(&len), 2);
      out.write(s.text, len);
      out.write(reinterpret_cast<const char*>(s.vec.data()), static_cast<std::streamsize>(kVecDim * 4));
      out.write(reinterpret_cast<const char*>(&s.created_at), sizeof(s.created_at));
    }
    out.flush();
    if (!out.good()) { out.close(); std::remove(tmp.c_str()); return 0; }
  }
  if (!atomic_replace_file(tmp, path)) { std::remove(tmp.c_str()); return 0; }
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
  if (hdr[0] != kMemMagic || (hdr[1] != 1u && hdr[1] != 2u) ||
      hdr[2] != kVecDim || hdr[3] > kMaxMem) return 0;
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
    if (hdr[1] >= 2u) {
      if (!rd(in, &s.created_at, sizeof(s.created_at))) return 0;
    } else {
      s.created_at = static_cast<uint64_t>(
          std::max<std::time_t>(0, std::time(nullptr)));
    }
    s.last_used = static_cast<uint64_t>(i) + 1;
    loaded.push_back(s);
  }
  if (in.peek() != std::char_traits<char>::eof()) return 0;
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
  if (!atomic_replace_file(tmp, target)) {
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
  normalize_utf8(query, bounded_len(query), true, normalized);
  const std::string intent = discourse_intent(normalized);
  const std::string topic = topic_from_query(normalized);
  std::string response;

  const bool asks_about_assistant =
      normalized.find("como voce faz isso") != std::string::npos ||
      normalized.find("como voce funciona") != std::string::npos ||
      normalized.find("quem e voce") != std::string::npos ||
      normalized.find("o que voce sabe fazer") != std::string::npos ||
      normalized.find("qual sua arquitetura") != std::string::npos ||
      normalized.find("qual e sua arquitetura") != std::string::npos;
  if (asks_about_assistant) {
    response = "Eu opero 100% localmente pelo meu córtex neural em C++17. "
               "Ele combina classificação de intenções, busca semântica BM25 "
               "com vetores de 64 dimensões e automação offline.";
    copy_utf8(out_text, static_cast<size_t>(out_size), response.c_str());
    return 1;
  }

  if (normalized.find("status do sistema") != std::string::npos ||
      normalized.find("estado do sistema") != std::string::npos ||
      normalized.find("como voce esta") != std::string::npos) {
    std::lock_guard<std::mutex> lock(g_mu);
    char stats[160] = {};
    std::snprintf(stats, sizeof(stats),
                  "Estou operando localmente. Modelo: %s; fatos de conhecimento: %u; "
                  "memórias: %u; inferências: %llu; alertas de anomalia: %llu.",
                  g_model.loaded ? "carregado" : "não carregado",
                  static_cast<unsigned>(g_knowledge.size()),
                  static_cast<unsigned>(g_mem.size()),
                  static_cast<unsigned long long>(g_infer_count.load()),
                  static_cast<unsigned long long>(g_anomaly_alerts.load()));
    response = stats;
    copy_utf8(out_text, static_cast<size_t>(out_size), response.c_str());
    return 1;
  }

  double calculation = 0.0;
  if (jb::math::evaluate_expression(normalized, calculation)) {
    char value[64] = {};
    std::snprintf(value, sizeof(value), "%.12g", calculation);
    response = "O resultado é ";
    response += value;
    response += ".";
    copy_utf8(out_text, static_cast<size_t>(out_size), response.c_str());
    return 1;
  }

  if (intent == "chat") {
    if (normalized.find("piada") != std::string::npos) {
      response = "Por que o computador foi ao médico? Porque estava com um vírus. "
                 "Continuo à disposição, senhor.";
    } else if (normalized.find("quem e voce") != std::string::npos) {
      response = "Sou J.A.R.V.I.S., seu assistente local. Posso organizar comandos, "
                 "consultar minha base de conhecimento e explicar assuntos sem depender de serviços externos.";
    } else if (normalized.find("como voce esta") != std::string::npos) {
      response = "Estou operando localmente e pronto para ajudar, senhor.";
    } else {
      response = "Olá, senhor. Estou operando localmente e pronto para ajudar.";
    }
    copy_utf8(out_text, static_cast<size_t>(out_size), response.c_str());
    return 1;
  }

  std::vector<KnowledgeHit> hits;
  std::vector<std::string> evidence;
  const std::string& retrieval_query = topic.empty() ? normalized : topic;
  Scratch query_terms;
  normalize_utf8(retrieval_query.data(), retrieval_query.size(), false, query_terms.norm);
  tokenize_norm(query_terms.norm, query_terms);
  std::vector<std::string> significant_terms;
  for (size_t i = 0; i < query_terms.ntok; ++i) {
    const std::string& token = query_terms.toks[i];
    if (token.size() >= 4 && !is_generic_topic_term(token)) {
      significant_terms.push_back(token);
    }
  }
  std::string compare_left;
  std::string compare_right;
  const bool comparing = jb::nlg::comparison_topics(
      normalized, compare_left, compare_right);
  KnowledgeHit left_hit{};
  KnowledgeHit right_hit{};
  bool has_left = false;
  bool has_right = false;
  {
    std::lock_guard<std::mutex> lock(g_mu);
    if (comparing) {
      const auto find_relevant = [](const std::string& subject,
                                    const std::string& other_subject,
                                    KnowledgeHit& selected) {
        Scratch terms;
        normalize_utf8(subject.data(), subject.size(), false, terms.norm);
        tokenize_norm(terms.norm, terms);
        std::vector<std::string> subject_terms;
        for (size_t i = 0; i < terms.ntok; ++i) {
          if (terms.toks[i].size() >= 3 &&
              !is_generic_topic_term(terms.toks[i])) {
            subject_terms.push_back(terms.toks[i]);
          }
        }
        if (subject_terms.empty()) return false;
        Scratch other_terms_scratch;
        normalize_utf8(other_subject.data(), other_subject.size(), false,
                       other_terms_scratch.norm);
        tokenize_norm(other_terms_scratch.norm, other_terms_scratch);
        std::vector<std::string> other_terms;
        for (size_t i = 0; i < other_terms_scratch.ntok; ++i) {
          if (other_terms_scratch.toks[i].size() >= 3 &&
              !is_generic_topic_term(other_terms_scratch.toks[i])) {
            other_terms.push_back(other_terms_scratch.toks[i]);
          }
        }
        const std::vector<KnowledgeHit> candidates =
            search_knowledge(subject, 64u);
        bool found_combined = false;
        KnowledgeHit combined{};
        for (const KnowledgeHit& candidate : candidates) {
          const KnowledgeFact& fact = g_knowledge[candidate.index];
          if (candidate.score >= 0.50f &&
              has_significant_match(fact, subject_terms)) {
            if (!other_terms.empty() &&
                has_significant_match(fact, other_terms)) {
              if (!found_combined) {
                combined = candidate;
                found_combined = true;
              }
              continue;
            }
            selected = candidate;
            return true;
          }
        }
        if (found_combined) selected = combined;
        return found_combined;
      };
      has_left = find_relevant(compare_left, compare_right, left_hit);
      has_right = find_relevant(compare_right, compare_left, right_hit);
      if (has_left && has_right) {
        evidence.push_back(jb::nlg::remove_repeated_heading(
            g_knowledge[left_hit.index].text, compare_left));
        evidence.push_back(jb::nlg::remove_repeated_heading(
            g_knowledge[right_hit.index].text, compare_right));
      }
    } else if (!significant_terms.empty()) {
      hits = search_knowledge(retrieval_query, 128u);
      hits.erase(std::remove_if(hits.begin(), hits.end(),
                                [&](const KnowledgeHit& hit) {
                                  const KnowledgeFact& fact = g_knowledge[hit.index];
                                  return hit.score < 0.50f ||
                                         !has_significant_match(fact, significant_terms);
                                }),
                 hits.end());
      const size_t max_evidence =
          intent == "study_plan" ? 4u : (intent == "explain" ? 1u : 2u);
      if (hits.size() > max_evidence) hits.resize(max_evidence);
      for (const KnowledgeHit& hit : hits) {
        if (!hits.empty() && !evidence.empty()) {
          const KnowledgeFact& previous = g_knowledge[hits.front().index];
          const KnowledgeFact& current = g_knowledge[hit.index];
          if (cosine(previous.embedding.data(), current.embedding.data()) >= 0.90f) {
            continue;
          }
        }
        evidence.push_back(jb::nlg::remove_repeated_heading(
            g_knowledge[hit.index].text, topic));
      }
    }
  }
  const std::vector<std::string> context = context_texts(context_json);
  if (comparing) {
    if (!has_left || !has_right) {
      response = jb::nlg::no_data_response(
          !has_left ? compare_left : compare_right);
    } else {
      response = "Comparação entre ";
      response += compare_left;
      response += " e ";
      response += compare_right;
      response += ":\n";
      response += compare_left;
      response += ": ";
      response += evidence[0];
      response += "\n";
      response += compare_right;
      response += ": ";
      response += evidence[1];
      response += "\nA diferença deve ser entendida a partir dessas características.";
    }
  } else if (hits.empty() && context.empty()) {
    response = jb::nlg::no_data_response(topic);
  } else if (intent == "study_plan") {
    response = "Roteiro de estudos para ";
    response += topic.empty() ? "o tema solicitado" : topic;
    response += ":\n";
    static const char* const stages[] = {
      "Fundamentos: defina os conceitos essenciais e explique-os com suas palavras.",
      "Exemplos guiados: reproduza casos pequenos e registre cada dúvida.",
      "Prática independente: resolva exercícios sem consultar a solução.",
      "Projeto aplicado: construa algo pequeno que use os conceitos estudados.",
      "Revisão espaçada: faça um teste, corrija lacunas e retome o conteúdo após alguns dias."
    };
    for (size_t i = 0; i < 5; ++i) {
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
      response = topic.empty() ? "Explicação: " : "Explicação sobre " + topic + ": ";
    } else {
      response = topic.empty() ? "Encontrei estas informações: " : "Sobre " + topic + ": ";
    }
    bool has_fact = false;
    for (const std::string& fact : evidence) {
      if (intent != "study_plan" &&
          (fact.find("Roteiro de estudos") != std::string::npos ||
           fact.find("roteiro de estudos") != std::string::npos)) continue;
      if (has_fact) response += " Além disso, ";
      response += fact;
      has_fact = true;
    }
    for (const std::string& item : context) {
      if (has_fact) response += " Como contexto adicional, ";
      response += item;
      has_fact = true;
    }
    if (has_fact && intent == "explain" && !hits.empty()) {
      std::unordered_set<std::string> excluded;
      for (const std::string& term : significant_terms) {
        excluded.insert(jb::nlp::stem(term));
      }
      std::lock_guard<std::mutex> lock(g_mu);
      const std::vector<std::string> related =
          jb::kg::related_concepts(g_knowledge[hits.front().index], excluded, 4);
      if (!related.empty()) {
        response += " Conceitos relacionados nesta base: ";
        for (size_t i = 0; i < related.size(); ++i) {
          if (i != 0) response += ", ";
          response += related[i];
        }
        response += ".";
      }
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