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

#include <atomic>
#include <chrono>
#include <cstdint>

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

}  // namespace rex::diagnostics
