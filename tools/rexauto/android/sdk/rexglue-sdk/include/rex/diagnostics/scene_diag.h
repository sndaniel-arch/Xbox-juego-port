#pragma once

// (Diagnóstico R35-A, caza v1.4.6 ronda 35: ¿qué escena está activa y por
// qué el menú nunca se activa?)
// Shared state for the scene-active diagnostic. Header-only on purpose: the
// writer (NtReadFile / NtReadFileScatter in xboxkrnl_io.cpp), the 1 Hz
// reader (GetDeviceState in sdl_input_driver.cpp) and the Confirm-edge
// counter (XamInputGetState in xam_input.cpp) live in three different files
// and must agree on the same state. All atomics, relaxed ordering, no locks:
// the writer fires on scene reads (rare), the reader samples once a second.
// The game has no reachable "current scene name" variable (vtable-driven
// update, data-driven hashed .isc names), so the scene is tracked by the
// bytes the guest actually reads from bundle_x360.ipk (see §1.3).
//
// (Diagnóstico R36, caza v1.4.6 ronda 36: el medidor R35-A registró CERO
// lecturas aunque el bosque se ve. La R35 filtraba por nombre exacto
// ("bundle_x360.ipk", sensible a mayúsculas: el nombre STFS son los bytes
// crudos del contenedor, sin normalizar) y por los 6 rangos (los reads
// fuera de rango se descartaban en silencio). La R36 registra TODOS los
// reads del .ipk, sin filtrar por rango, con el nombre real que ve el
// runtime, y el primer read de cada otro archivo, para que el próximo
// test muestre por dónde entran de verdad los bytes de las escenas.)

#include <atomic>
#include <chrono>
#include <cstdint>
#include <string>

namespace rex::diagnostics {

// Byte ranges of the title-screen scenes and their menu dependencies inside
// bundle_x360.ipk, from tools/audio/work/ipk_listings/bundle_x360.ipk.txt.
// The three .isc and both .tpl are ZSIZE=0 (stored): the guest reads them at
// exactly these offsets. tx_press_start.tga.ckd is compressed (SIZE=524392,
// ZSIZE=86822): the guest reads the 86822 compressed bytes.
struct SceneRange {
  const char* tag;   // short tag for the log line
  uint64_t off;      // file offset inside bundle_x360.ipk
  uint64_t len;      // bytes the guest reads (ZSIZE when compressed, else SIZE)
  bool is_menu_dep;  // mainmenu_logo / mainmenubutton (menu dependencies)
};
inline constexpr SceneRange kSceneRanges[] = {
    {"pressstartmenu", 35363022, 1554, false},
    {"startscene", 35381142, 46422, false},
    {"mainmenu_x360", 35319508, 6356, false},
    {"mainmenu_logo", 35318806, 702, true},
    {"mainmenubutton", 35330198, 16364, true},
    {"tx_press_start", 35443944, 86822, false},
};
inline constexpr std::size_t kSceneRangeCount =
    sizeof(kSceneRanges) / sizeof(kSceneRanges[0]);
// Index of mainmenu_x360.isc.ckd in kSceneRanges.
inline constexpr int kMainMenuIscIndex = 2;

struct SceneDiagState {
  std::atomic<int> last_range{-1};       // index into kSceneRanges, or -1
  std::atomic<uint64_t> last_read_ms{0}; // steady_clock ms of the last range read
  std::atomic<uint32_t> read_count[kSceneRangeCount]{};  // per-range read counts
  std::atomic<uint64_t> first_menu_read_ms{0};  // first mainmenu read, 0 = never
  std::atomic<uint32_t> a_edges{0};      // Confirm (A) rising edges seen
  std::atomic<uint32_t> start_edges{0};  // START rising edges seen
  // (R36.) Todos los reads del .ipk, sin filtrar por rango.
  std::atomic<uint32_t> ipk_reads_total{0};     // reads del .ipk (cualquier rango)
  std::atomic<uint32_t> ipk_reads_untracked{0}; // reads del .ipk fuera de los 6 rangos
  std::atomic<uint64_t> last_ipk_off{0};        // offset del último read del .ipk
  std::atomic<uint32_t> last_ipk_len{0};        // bytes pedidos en ese read
  std::atomic<uint64_t> last_ipk_ms{0};         // cuándo (steady_clock ms)
  std::atomic<uint32_t> other_files_seen{0};    // nº de otros archivos con >=1 read
  std::atomic<uint32_t> other_reads_total{0};   // reads de archivos que no son .ipk
};

inline SceneDiagState& SceneDiag() {
  static SceneDiagState s;
  return s;
}

inline uint64_t SceneDiagNowMs() {
  return static_cast<uint64_t>(
      std::chrono::duration_cast<std::chrono::milliseconds>(
          std::chrono::steady_clock::now().time_since_epoch())
          .count());
}

// Index of the tracked range overlapping [off, off+len), or -1.
inline int FindSceneRange(uint64_t off, uint64_t len) {
  for (std::size_t i = 0; i < kSceneRangeCount; ++i) {
    const auto& r = kSceneRanges[i];
    if (off < r.off + r.len && off + len > r.off) {
      return static_cast<int>(i);
    }
  }
  return -1;
}

// Record a read that overlapped range `index`. Called after a successful
// read, only for bundle_x360.ipk reads that overlap a tracked range.
inline void NoteSceneRead(int index) {
  auto& s = SceneDiag();
  const uint64_t now = SceneDiagNowMs();
  s.last_range.store(index, std::memory_order_relaxed);
  s.last_read_ms.store(now, std::memory_order_relaxed);
  s.read_count[index].fetch_add(1, std::memory_order_relaxed);
  if (index == kMainMenuIscIndex &&
      s.first_menu_read_ms.load(std::memory_order_relaxed) == 0) {
    s.first_menu_read_ms.store(now, std::memory_order_relaxed);
  }
}

// (R36.) Comparación de nombres sin distinguir mayúsculas/minúsculas
// (ASCII). El nombre viene de Entry::name_ (bytes crudos del contenedor
// STFS o del host, sin normalizar la caja); la R35 comparaba con ==
// exacto y un "BUNDLE_X360.IPK" habría descartado todos los reads en
// silencio. Sin locale, sin alocaciones.
inline bool AsciiFoldEqual(char a, char b) {
  if (a >= 'A' && a <= 'Z') a = static_cast<char>(a - 'A' + 'a');
  if (b >= 'A' && b <= 'Z') b = static_cast<char>(b - 'A' + 'a');
  return a == b;
}

// True cuando `name` termina en ".ipk", sin distinguir la caja.
inline bool IsIpkFile(const std::string& name) {
  if (name.size() < 4) return false;
  const char* tail = name.data() + name.size() - 4;
  return AsciiFoldEqual(tail[0], '.') && AsciiFoldEqual(tail[1], 'i') &&
         AsciiFoldEqual(tail[2], 'p') && AsciiFoldEqual(tail[3], 'k');
}

// True cuando `name` es "bundle_x360.ipk", sin distinguir la caja.
inline bool IsBundleIpk(const std::string& name) {
  static const char kBundle[] = "bundle_x360.ipk";
  if (name.size() != sizeof(kBundle) - 1) return false;
  for (std::size_t i = 0; i < sizeof(kBundle) - 1; ++i) {
    if (!AsciiFoldEqual(name[i], kBundle[i])) return false;
  }
  return true;
}

// Record a read on any .ipk handle, sin filtrar por rango. El test de
// rangos solo clasifica después (range >= 0 -> NoteSceneRead, como antes).
inline void NoteIpkRead(uint64_t off, uint32_t len, int range) {
  auto& s = SceneDiag();
  s.ipk_reads_total.fetch_add(1, std::memory_order_relaxed);
  if (range < 0) s.ipk_reads_untracked.fetch_add(1, std::memory_order_relaxed);
  s.last_ipk_off.store(off, std::memory_order_relaxed);
  s.last_ipk_len.store(len, std::memory_order_relaxed);
  s.last_ipk_ms.store(SceneDiagNowMs(), std::memory_order_relaxed);
}

// Tabla de huellas de nombres ya vistos (solo primer read por archivo).
// 64 huecos, FNV-1a 64 bits, sonda lineal, sin bloqueos: el hook corre en
// cada read del guest y el camino rápido es una carga atómica. Un choque
// de hash entre dos nombres distintos escondería el segundo (documentado);
// la tabla llena deja de registrar nombres nuevos pero sigue contando.
inline std::atomic<uint64_t> g_other_file_hashes[64]{};

inline uint64_t OtherFileHash(const std::string& name) {
  uint64_t h = 14695981039346656037ULL;
  for (char c : name) {
    h ^= static_cast<uint64_t>(static_cast<unsigned char>(c));
    h *= 1099511628211ULL;
  }
  return h == 0 ? 1 : h;
}

// True la primera vez que este nombre de archivo se ve con bytes_read > 0.
// El que llama registra la línea de log; aquí solo se cuenta y se marca.
inline bool NoteOtherFileRead(const std::string& name) {
  auto& s = SceneDiag();
  s.other_reads_total.fetch_add(1, std::memory_order_relaxed);
  const uint64_t h = OtherFileHash(name);
  for (std::size_t probe = 0; probe < 64; ++probe) {
    const std::size_t slot = (h + probe) & 63;
    uint64_t cur = g_other_file_hashes[slot].load(std::memory_order_relaxed);
    if (cur == h) return false;  // ya visto
    if (cur == 0 &&
        g_other_file_hashes[slot].compare_exchange_strong(
            cur, h, std::memory_order_relaxed, std::memory_order_relaxed)) {
      s.other_files_seen.fetch_add(1, std::memory_order_relaxed);
      return true;
    }
    // Otro hilo reclamó el hueco entre la carga y el CAS: reintentar.
  }
  return false;  // tabla llena: contado, pero sin línea de log
}

}  // namespace rex::diagnostics
