/**
 * @file        ui/rex_app.cpp
 * @brief       ReXApp implementation - compiled as part of the consumer executable
 *
 * @copyright   Copyright (c) 2026 Tom Clay <tomc@tctechstuff.com>
 *              All rights reserved.
 *
 * @license     BSD 3-Clause License
 *              See LICENSE file in the project root for full license text.
 */

#include <rex/rex_app.h>

#include <cstdint>
#include <cstdlib>
#include <chrono>
#include <fstream>
#include <sstream>
#include <string>
#include <thread>

#if REX_PLATFORM_ANDROID
#include <sched.h>

#include <rex/graphics/command_processor.h>
#include <rex/thread/big_core_affinity.h>
#endif

#include <rex/assert.h>
#include <rex/cvar.h>
#include <rex/ui/flags.h>
#include <rex/kernel/crt/heap.h>
#include <rex/filesystem.h>
#include <rex/filesystem/stfs_asset.h>
#include <rex/logging/sink.h>
#include <rex/logging.h>
#include <rex/ui/overlay/achievement_toast.h>
#include <rex/ui/overlay/achievements_overlay.h>
#include <rex/ui/overlay/console_overlay.h>
#include <rex/ui/overlay/debug_overlay.h>
#include <rex/ui/overlay/settings_overlay.h>
#include <rex/audio/audio_system.h>
#include <rex/audio/sdl/sdl_audio_system.h>
#include <rex/input/input_system.h>
#include <rex/kernel/init.h>
#include <rex/string/numeric.h>
#include <rex/system.h>
#include <rex/system/achievement_manager.h>
#include <rex/system/gpu_plugin.h>
#include <rex/system/kernel_state.h>
#include <rex/system/xthread.h>
#include <rex/ui/graphics_provider.h>
#include <rex/ui/keybinds.h>
#include <rex/version.h>

#include <fmt/format.h>
#include <imgui.h>

#include <algorithm>
#include <filesystem>
#include <string_view>

REXCVAR_DEFINE_STRING(gpu_plugin, "", "GPU",
                      "GPU emulation plugin to load at startup (e.g. 'xenos'); empty disables "
                      "GPU emulation")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);

#if REX_PLATFORM_ANDROID
// (Run #11, F1.) Forced big-core affinity mask for the guest main thread
// (and, via CallInThread, the command processor worker). 0 = auto-detect
// the fastest cluster from sysfs (see rex/thread/big_core_affinity.h).
// On the G99 the A76s are CPUs 6-7, so 0xC0 forces them when the detector
// cannot read the device (e.g. sysfs unreadable on Android 16). The mask
// is verified by reading the affinity back after the set.
REXCVAR_DEFINE_UINT64(pin_big_cores_mask, 0, "System",
                      "Forced affinity mask for the guest main thread (e.g. 0xC0 for the "
                      "G99 A76s); 0 = auto-detect the fastest cores")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
#endif

namespace rex {

// --- ReXApp ---

ReXApp::~ReXApp() = default;

ReXApp::ReXApp(ui::WindowedAppContext& ctx, std::string_view name, PPCImageInfo ppc_info,
               std::string_view usage)
    : WindowedApp(ctx, name, usage), ppc_info_(ppc_info) {}

std::unique_ptr<ui::ImGuiDialog> ReXApp::CreateAchievementsOverlay() {
  if (!runtime_ || !runtime_->kernel_state() || !imgui_drawer_ || !immediate_drawer_) {
    return nullptr;
  }
  return std::make_unique<ui::AchievementsOverlayDialog>(
      imgui_drawer_.get(), immediate_drawer_.get(), runtime_.get(), &achievements());
}

std::unique_ptr<ui::AchievementNotificationDialog> ReXApp::CreateAchievementNotificationDialog() {
  if (!imgui_drawer_ || !immediate_drawer_ || !runtime_) {
    return nullptr;
  }
  return std::make_unique<ui::AchievementToastDialog>(imgui_drawer_.get(), immediate_drawer_.get(),
                                                      runtime_.get());
}

system::AchievementManager& ReXApp::achievements() const {
  assert_not_null(runtime_);
  assert_not_null(runtime_->kernel_state());
  return runtime_->kernel_state()->achievements();
}

bool ReXApp::OnInitialize() {
  if (!SetupEnvironment())
    return false;
  if (!SetupPresentation())
    return false;

  auto paths = OnFinalizePaths(resolved_defaults_, MakeResumeCallback());
  if (!paths) {
    // Async: consumer will invoke resume when ready. OnInitialize returns
    // true so the event loop keeps pumping (wizard dialogs render).
    return true;
  }

  if (!ConstructRuntime(*paths))
    return false;
  LaunchModule();
  return true;
}

bool ReXApp::SetupEnvironment() {
  auto exe_dir = rex::filesystem::GetExecutableFolder();

  std::filesystem::path game_dir;
  std::string game_data_cvar = REXCVAR_GET(game_data_root);
  if (!game_data_cvar.empty()) {
    game_dir = game_data_cvar;
  }

  // User data: cvar override, or platform user directory
  std::filesystem::path user_dir;
  std::string user_data_cvar = REXCVAR_GET(user_data_root);
  if (!user_data_cvar.empty()) {
    user_dir = user_data_cvar;
  } else {
    user_dir = rex::filesystem::GetUserFolder() / GetName();
  }

  // Update data: cvar override, or empty (opt-in)
  std::filesystem::path update_dir;
  std::string update_data_cvar = REXCVAR_GET(update_data_root);
  if (!update_data_cvar.empty()) {
    update_dir = update_data_cvar;
  }

  // Cache: cvar override, or user_dir/cache
  std::filesystem::path cache_dir;
  std::string cache_root_cvar = REXCVAR_GET(cache_root);
  if (!cache_root_cvar.empty()) {
    cache_dir = cache_root_cvar;
  } else {
    cache_dir = user_dir / "cache";
  }

  std::filesystem::path metadata_dir;
  std::string metadata_root_cvar = REXCVAR_GET(metadata_root);
  if (!metadata_root_cvar.empty()) {
    metadata_dir = metadata_root_cvar;
  }

  PathConfig path_config{game_dir,  user_dir,     update_dir,
                         cache_dir, metadata_dir, exe_dir / (std::string(GetName()) + ".toml")};
  std::error_code ec_r316_2;
  OnConfigurePaths(path_config);
  game_data_root_ = path_config.game_data_root;
  user_data_root_ = path_config.user_data_root;
  update_data_root_ = path_config.update_data_root;
  cache_root_ = path_config.cache_root;
  metadata_root_ = path_config.metadata_root;
  config_path_ = path_config.config_path;
  resolved_defaults_ = std::move(path_config);

  // Load config FIRST so log cvars have final values
  if (std::filesystem::exists(config_path_, ec_r316_2))
    rex::cvar::LoadConfig(config_path_);

  // Late-phase logging
  std::string log_file_cvar = REXCVAR_GET(log_file);
  std::string log_level_str = REXCVAR_GET(log_level);
  if (REXCVAR_GET(log_verbose) && log_level_str == "info")
    log_level_str = "trace";

  auto category_levels = rex::ParseCategoryLevelsFromConfig(config_path_);
  auto log_config = rex::BuildLogConfig(log_file_cvar.empty() ? nullptr : log_file_cvar.c_str(),
                                        log_level_str, category_levels);
  if (log_file_cvar.empty()) {
    log_config.app_name = std::string(GetName());
    log_config.log_dir = (exe_dir / "logs").string();
  }
  std::error_code ec;

  rex::InitLogging(log_config);
  rex::RegisterLogLevelCallback();

  log_sink_ = std::make_shared<rex::LogCaptureSink>();
  rex::AddSink(log_sink_);

  OnPostInitLogging();

  if (std::filesystem::exists(config_path_, ec))
    REXLOG_DEBUG("Loaded config: {}", config_path_.filename().string());

  REXLOG_DEBUG("{} starting", GetName());
  if (!game_data_root_.empty()) {
    REXLOG_DEBUG("  Game directory: {}", game_data_root_.string());
  }
  if (!user_data_root_.empty()) {
    REXLOG_DEBUG("  User data:      {}", user_data_root_.string());
  }
  if (!update_data_root_.empty()) {
    REXLOG_DEBUG("  Update data:    {}", update_data_root_.string());
  }
  REXLOG_DEBUG("  Cache root:     {}", cache_root_.string());
  if (!metadata_root_.empty()) {
    REXLOG_DEBUG("  Metadata root:  {}", metadata_root_.string());
  }

  return true;
}

bool ReXApp::ConstructRuntime(const PathConfig& paths) {
  // Capture this now: Runtime::Setup -> SetupVfs takes (clears) the stored
  // source when it mounts the container, so later checks in this function
  // must use the captured value, not the global.
  const bool stfs_asset_source = rex::filesystem::HasStfsAssetSource();
  // An empty game_data_root is only valid when the game comes from an STFS
  // asset inside the APK (the app registered its openFd triple before the
  // runtime was created); Runtime::SetupVfs mounts that container instead
  // of a host directory. Without it, the historical error stands.
  if (paths.game_data_root.empty() && !stfs_asset_source) {
    auto msg = std::string("--game_data_root was not provided.");
    REXLOG_ERROR("{}", msg);
    rex::ShowSimpleMessageBox(rex::SimpleMessageBoxType::Error, msg);
    return false;
  }
  std::error_code ec_r316_1;
  if (!paths.game_data_root.empty() && !std::filesystem::is_directory(paths.game_data_root, ec_r316_1)) {
    auto msg = fmt::format("--game_data_root does not exist: {}", paths.game_data_root.string());
    REXLOG_ERROR("{}", msg);
    rex::ShowSimpleMessageBox(rex::SimpleMessageBoxType::Error, msg);
    return false;
  }

  game_data_root_ = paths.game_data_root;
  user_data_root_ = paths.user_data_root;
  update_data_root_ = paths.update_data_root;
  cache_root_ = paths.cache_root;
  metadata_root_ = paths.metadata_root;

  runtime_ =
      std::make_unique<rex::Runtime>(paths.game_data_root, paths.user_data_root,
                                     paths.update_data_root, paths.cache_root, paths.metadata_root);
  runtime_->set_app_context(&app_context());

  // Window and ImGui drawer already exist from SetupPresentation; publish them
  // to the runtime before Setup so hooks and native rendering see them.
  if (window_) {
    runtime_->set_display_window(window_.get());
  }
  if (imgui_drawer_) {
    runtime_->set_imgui_drawer(imgui_drawer_.get());
  }

  auto status = runtime_->Setup(ppc_info_, std::move(config_));
  if (XFAILED(status)) {
    REXLOG_ERROR("Runtime setup failed: {:08X}", status);
    return false;
  }

  if (window_ && runtime_->input_system()) {
    static_cast<rex::input::InputSystem*>(runtime_->input_system())->AttachWindow(window_.get());
  }

  if (ppc_info_.register_modules) {
    ppc_info_.register_modules(runtime_->kernel_state());
  }

  if (imgui_drawer_) {
    auto* input_sys = static_cast<rex::input::InputSystem*>(runtime_->input_system());
    if (input_sys) {
      input_sys->SetActiveCallback([this]() {
        if (!debug_overlay_ && !console_overlay_ && !settings_overlay_ && !achievements_overlay_)
          return true;
        return !imgui_drawer_->GetIO().WantCaptureMouse;
      });
    }
  }

  std::string xex_image = "game:\\default.xex";
  OnLoadXexImage(xex_image);

  // Mirrors the game:\ / d:\ -> game_data_root mapping in Runtime::SetupVfs.
  // Skipped when the game comes from an STFS asset inside the APK: there is
  // no host directory holding default.xex, and LoadXexImage below loads it
  // from the mounted container instead.
  if (!stfs_asset_source) {
    constexpr std::string_view kGameDevice = "game:\\";
    constexpr std::string_view kDDevice = "d:\\";
    std::string_view tail = xex_image;
    if (tail.starts_with(kGameDevice)) {
      tail.remove_prefix(kGameDevice.size());
    } else if (tail.starts_with(kDDevice)) {
      tail.remove_prefix(kDDevice.size());
    }
    std::string host_tail{tail};
    std::error_code ec;
    std::replace(host_tail.begin(), host_tail.end(), '\\', '/');
    auto xex_host = paths.game_data_root / host_tail;
    if (!std::filesystem::is_regular_file(xex_host, ec)) {
      auto msg = fmt::format("Entrypoint XEX not found: {}", xex_host.string());
      REXLOG_ERROR("{}", msg);
      rex::ShowSimpleMessageBox(rex::SimpleMessageBoxType::Error, msg);
      return false;
    }
  }

  status = runtime_->LoadXexImage(xex_image);
  if (XFAILED(status)) {
    auto msg = fmt::format("Failed to load XEX ({}): {:08X}", xex_image, status);
    REXLOG_ERROR("{}", msg);
    rex::ShowSimpleMessageBox(rex::SimpleMessageBoxType::Error, msg);
    return false;
  }

  OnPostLoadXexImage();

  if (ppc_info_.rexcrt_heap) {
    if (!rex::kernel::crt::InitHeap(REXCVAR_GET(rexcrt_heap_size_mb), runtime_->memory())) {
      REXLOG_ERROR("Failed to initialize rexcrt heap");
      return false;
    }
  }

  OnPostSetup();

  return true;
}

bool ReXApp::SetupPresentation() {
  config_.gpu_plugin = REXCVAR_GET(gpu_plugin);
  config_.audio_factory = REX_AUDIO_BACKEND(rex::audio::sdl::SDLAudioSystem);
  config_.input_factory = REX_INPUT_BACKEND(rex::input::CreateDefaultInputSystem);
  config_.kernel_init = rex::kernel::InitializeKernel;

  OnPreSetup(config_);

  if (!config_.graphics && !config_.gpu_plugin.empty()) {
    config_.graphics = rex::system::LoadGpuPlugin(config_.gpu_plugin);
    if (!config_.graphics) {
      // Fatal by design: no silent headless fallback.
      auto msg =
          fmt::format("Failed to load GPU plugin '{}'. See log for details.", config_.gpu_plugin);
      REXLOG_ERROR("{}", msg);
      rex::ShowSimpleMessageBox(rex::SimpleMessageBoxType::Error, msg);
      return false;
    }
  }

  if (config_.graphics) {
    X_STATUS status = config_.graphics->SetupPresentation(&app_context());
    if (XFAILED(status)) {
      REXLOG_ERROR("Graphics presentation setup failed: {:08X}", status);
      return false;
    }
  }

  // Create window
  window_ = rex::ui::Window::Create(app_context(), GetName(), 1280, 720);
  if (!window_) {
    REXLOG_ERROR("Failed to create window");
    return false;
  }

  // Set window title with SDK build stamp
  std::string title = std::string(GetName()) + " " + REXGLUE_BUILD_TITLE;
  window_->SetTitle(title);

  window_->AddListener(this);
  window_->AddInputListener(this, 0);

  if (REXCVAR_GET(fullscreen)) {
    window_->SetFullscreen(true);
  }
  rex::cvar::RegisterChangeCallback("fullscreen", [this](std::string_view, std::string_view value) {
    if (window_) {
      window_->SetFullscreen(rex::string::from_string<bool>(value, false));
    }
  });
  if (!window_->Open()) {
    REXLOG_ERROR("Failed to open window");
    return false;
  }

  auto* graphics_system = config_.graphics.get();
  if (graphics_system && graphics_system->presenter()) {
    // SDK mode: the emulated-Xenos presenter drives the overlays.
    auto* presenter = graphics_system->presenter();
    auto* provider = graphics_system->provider();
    if (provider) {
      immediate_drawer_ = provider->CreateImmediateDrawer();
      if (immediate_drawer_) {
        immediate_drawer_->SetPresenter(presenter);
        SetupOverlays(presenter, immediate_drawer_.get());
      }
    }
    window_->SetPresenter(presenter);
  } else if (!graphics_system) {
    // Detached mode: the app brings its own renderer and drives its own paint
    // loop. ReXApp owns the returned drawer via immediate_drawer_.
    immediate_drawer_ = OnCreateImmediateDrawer();
    if (immediate_drawer_) {
      SetupOverlays(/*presenter=*/nullptr, immediate_drawer_.get());
      // No window_->SetPresenter, no drawer SetPresenter: the app owns the
      // surface and the present cadence.
    }
  }

  return true;
}

void ReXApp::SetupOverlays(rex::ui::Presenter* presenter, rex::ui::ImmediateDrawer* drawer) {
  imgui_drawer_ = std::make_unique<rex::ui::ImGuiDrawer>(
      window_.get(), 64, [this](ImFontAtlas* atlas) { OnConfigureFonts(atlas); },
      [this](ImGuiStyle& imgui_style, rex::ui::Style& ui_style) {
        OnConfigureStyle(imgui_style, ui_style);
      });
  // presenter is nullptr in detached mode; ImGuiDrawer tolerates that and the
  // gated eager font upload in SetImmediateDrawer is skipped (font uploads
  // lazily on the first Draw instead).
  imgui_drawer_->SetPresenterAndImmediateDrawer(presenter, drawer);
  rex::ui::RegisterBind("bind_debug_overlay", "F3", "Toggle debug overlay", [this] {
    if (debug_overlay_) {
      debug_overlay_.reset();
    } else {
      debug_overlay_ =
          std::make_unique<ui::DebugOverlayDialog>(imgui_drawer_.get(), frame_stats_provider_);
    }
  });
  rex::ui::RegisterBind("bind_console", "Backtick", "Toggle console overlay", [this] {
    if (console_overlay_) {
      console_overlay_.reset();
    } else {
      console_overlay_ = std::make_unique<ui::ConsoleDialog>(imgui_drawer_.get(), log_sink_);
    }
  });
  rex::ui::RegisterBind("bind_settings", "F4", "Toggle settings overlay", [this] {
    if (settings_overlay_) {
      settings_overlay_.reset();
    } else {
      settings_overlay_ = std::make_unique<ui::SettingsDialog>(imgui_drawer_.get(), config_path_);
    }
  });
  rex::ui::RegisterBind("bind_achievements", "F7", "Toggle achievements overlay", [this] {
    if (achievements_overlay_) {
      achievements_overlay_.reset();
    } else {
      achievements_overlay_ = CreateAchievementsOverlay();
    }
  });

  OnCreateDialogs(imgui_drawer_.get());
}

#if REX_PLATFORM_ANDROID
// Pinning to the device's fastest ("big") cores lives in
// rex/thread/big_core_affinity.h (shared with the pipeline creation
// threads and the command processor worker): the guest main thread is
// the CPU bottleneck (96% of a core in the v1.3 phone profile), so it
// belongs on the fastest cluster, not wherever the scheduler happened
// to place it. The layout is read from the device at startup - nothing
// is assumed about the SoC (the G99 is 2x Cortex-A76 + 6x Cortex-A55,
// but another phone may differ).
//
// This is a HOST decision about one thread. It does not touch the
// guest's own affinity requests, which stay ignored via
// --ignore_thread_affinities (those map 360 CPU indices to single host
// CPUs; see XThread::SetActiveCpu).
#endif  // REX_PLATFORM_ANDROID

void ReXApp::LaunchModule() {  app_context().CallInUIThreadDeferred([this]() {
    // Register the achievement notification callback now that the runtime and
    // KernelState are guaranteed to exist. Done here (not OnCreateDialogs)
    // because KernelState is null during SetupPresentation.
    if (!achievement_notification_) {
      achievement_notification_ =
          std::shared_ptr<ui::AchievementNotificationDialog>(CreateAchievementNotificationDialog());
    }
    if (achievement_notification_ && achievement_notification_listener_ == 0 && runtime_ &&
        runtime_->kernel_state()) {
      std::weak_ptr<ui::AchievementNotificationDialog> notification = achievement_notification_;
      achievement_notification_listener_ = achievements().RegisterNotificationCallback(
          [notification](const rex::system::AchievementEvent& event) {
            if (auto dialog = notification.lock()) {
              dialog->Push(event);
            }
          });
    }

    OnPreLaunchModule();

    auto main_thread = runtime_->PrepareModuleLaunch();
    if (!main_thread) {
      REXLOG_ERROR("Failed to launch module");
      app_context().QuitFromUIThread();
      return;
    }

#if REX_PLATFORM_ANDROID
    // Pin the guest main thread to the device's fastest cores (big cluster).
    // The mask resolves once here: pin_big_cores_mask cvar (0 = auto-detect
    // from sysfs, see rex/thread/big_core_affinity.h). Done before Resume()
    // so the thread starts on a big core. PinThreadToBigCores verifies the
    // affinity by reading it back: set_affinity_mask() cannot report
    // failure (assert_always() is a no-op in Release), so the old code's
    // unconditional "Pinning..." line proved nothing.
    const uint64_t big_core_mask =
        rex::big_core::ResolveBigCoreMask(REXCVAR_GET(pin_big_cores_mask));
    rex::big_core::PinThreadToBigCores(main_thread->thread(), big_core_mask,
                                       "guest main thread");

    // Pin the command processor ("GPU Commands") worker too. It lives in
    // librexgpu-xenos.so, whose cvar registry copy cannot see
    // pin_big_cores_mask (rexcore is an OBJECT library), so the effective
    // mask resolved above is passed by value through the IGraphicsSystem
    // pin_command_processor_thread() capability, which runs the pin on the
    // worker thread itself inside the plugin (the app never calls the
    // plugin's CommandProcessor directly — run #13 link failure).
    if (auto* graphics_system = runtime_->graphics_system()) {
      graphics_system->pin_command_processor_thread(big_core_mask);
    }
#endif

    auto* graphics_system = runtime_->graphics_system();
    if (graphics_system && !runtime_->cache_root().empty()) {
      uint32_t title_id = runtime_->kernel_state()->title_id();
      if (title_id != 0) {
        REXLOG_INFO("Initializing shader storage for title {:08X}...", title_id);
        // (Caza v1.4.6 ronda 29, A3-R29-01.) Non-blocking warm-up (T2):
        // `false` enqueues the stored pipelines on the persistent
        // creation queue in priority order instead of creating them all
        // before the title appears — the old `true` stalled startup for
        // one vkCreateGraphicsPipelines per stored pipeline (the
        // "Cargando..." the user sees). The title now renders while the
        // queue drains in the background; draws for a pipeline still
        // queued are skipped for that submission and retried on a later
        // one. The blocking path is kept for callers that need the
        // storage ready before the first draw (tools / tests), and as
        // the fallback when there are no creation threads at all.
        // R34-A DIAG: blocking warm-up (true) = R23 behavior. If the menu
        // returns, the non-blocking warm-up latched a bad title state; if
        // not, the warm-up is fully exonerated and the cause is the menu
        // scene load itself.
        graphics_system->InitializeShaderStorage(runtime_->cache_root(), title_id, true);
      }
    }

    OnPostLaunchModule(main_thread.get());
    main_thread->Resume();

#if REX_PLATFORM_ANDROID
    // (Run #11, F1; R25, A3-R25-01.) Sample which CPU the guest threads REALLY run on:
    // 1 Hz for the first 10 s. sched_getcpu() here would report the
    // *caller's* CPU (this lambda runs on the UI thread), so the sampler
    // reads /proc/self/task/<tid>/stat (field 39, processor) for every thread
    // whose comm starts with "Main XThread" (KernelState names the launch
    // thread that) or "XThread" (XThread::Create names later guest threads
    // "XThread{:04X}", xthread.cpp:490; pthread names truncate to 15 chars).
    // R25: the run #11 sampler only watched the main thread, and only the
    // main thread and the command processor are pinned to the big cores; the
    // other guest threads run wherever the scheduler puts them. This version
    // keeps one CPU histogram per guest thread and reports the big-core share
    // of each, so the next phone run shows whether any guest thread is stuck
    // on the little cores. Log-only: no affinity is changed here. Detached:
    // it owns nothing but its own copies and exits after the 10th sample.
    // big_core_mask is captured by value (resolved just above, same scope).
    std::thread([big_core_mask]() {
      struct ThreadCpuSamples {
        int tid = -1;
        std::string comm;
        uint64_t cpus[64] = {};
        int found = 0;
      };
      // 32 slots: the guest rarely has more live threads at once; any extra
      // thread is counted as overflow instead of growing the table mid-run.
      ThreadCpuSamples threads[32] = {};
      int thread_count = 0;
      int overflow_threads = 0;
      for (int sample = 1; sample <= 10; ++sample) {
        std::this_thread::sleep_for(std::chrono::seconds(1));
        bool main_seen = false;
        std::error_code ec;  // Fresh per sample: a stale error must not abort the next one.
        for (const auto& entry :
             std::filesystem::directory_iterator("/proc/self/task", ec)) {
          if (ec) {
            break;
          }
          std::ifstream comm_file(entry.path() / "comm");
          std::string comm;
          std::getline(comm_file, comm);
          const bool is_main = comm.rfind("Main XThread", 0) == 0;
          const bool is_guest = comm.rfind("XThread", 0) == 0;
          if (!is_main && !is_guest) {
            continue;
          }
          // stat is "pid (comm) state ppid ... processor ..."; comm itself
          // contains parens, so split after the LAST ')' - the fields after
          // it start at field 3 (state), making processor (field 39)
          // token 36.
          std::ifstream stat_file(entry.path() / "stat");
          std::string stat_line;
          std::getline(stat_file, stat_line);
          const size_t close_paren = stat_line.rfind(')');
          if (close_paren == std::string::npos) {
            continue;
          }
          std::istringstream rest(stat_line.substr(close_paren + 1));
          std::string token;
          int token_index = 0;
          int cpu = -1;
          while (rest >> token) {
            if (token_index == 36) {
              cpu = std::atoi(token.c_str());
              break;
            }
            ++token_index;
          }
          if (cpu < 0 || cpu >= 64) {
            continue;
          }
          const int tid = std::atoi(entry.path().filename().string().c_str());
          ThreadCpuSamples* slot = nullptr;
          for (int i = 0; i < thread_count; ++i) {
            if (threads[i].tid == tid) {
              slot = &threads[i];
              break;
            }
          }
          if (!slot) {
            if (thread_count >= 32) {
              ++overflow_threads;
              continue;
            }
            slot = &threads[thread_count++];
            slot->tid = tid;
            slot->comm = comm;
          }
          slot->cpus[cpu]++;
          slot->found++;
          if (is_main) {
            main_seen = true;
            REXLOG_INFO("Guest main thread CPU sample {}/10: CPU {} (tid {})", sample, cpu,
                        tid);
          }
        }
        if (!main_seen) {
          REXLOG_WARN("Guest main thread CPU sample {}/10: thread 'Main XThread' not found "
                      "in /proc/self/task yet",
                      sample);
        }
      }
      if (thread_count == 0) {
        REXLOG_WARN("Guest thread CPU samples (10s): no 'Main XThread'/'XThread' thread "
                    "found in /proc/self/task; the pin could not be confirmed from the CPU "
                    "side");
      } else {
        for (int i = 0; i < thread_count; ++i) {
          const ThreadCpuSamples& t = threads[i];
          std::string summary;
          int big_core_samples = 0;
          for (int cpu = 0; cpu < 64; ++cpu) {
            if (t.cpus[cpu] == 0) {
              continue;
            }
            if (!summary.empty()) {
              summary += ", ";
            }
            summary += fmt::format("CPU{} x{}", cpu, t.cpus[cpu]);
            if (big_core_mask & (uint64_t(1) << cpu)) {
              big_core_samples += static_cast<int>(t.cpus[cpu]);
            }
          }
          REXLOG_INFO("Guest thread '{}' (tid {}) CPU samples (10s, found {}/10): {} "
                      "(big-core samples: {}/{})",
                      t.comm, t.tid, t.found, summary, big_core_samples, t.found);
        }
        if (overflow_threads > 0) {
          REXLOG_WARN("Guest thread CPU samples (10s): {} extra guest thread(s) did not fit "
                      "the 32-slot table and were not counted",
                      overflow_threads);
        }
      }
    }).detach();
#endif

    module_thread_ = std::thread([this, main_thread = std::move(main_thread)]() mutable {
      main_thread->Wait(0, 0, 0, nullptr);
      OnGuestThreadExit(main_thread.get());
      REXLOG_INFO("Execution complete");
      if (!shutting_down_.load(std::memory_order_acquire)) {
        app_context().CallInUIThread([this]() { app_context().QuitFromUIThread(); });
      }
    });
  });
}

std::function<void(PathConfig)> ReXApp::MakeResumeCallback() {
  return [this](PathConfig paths) {
    if (shutting_down_.load(std::memory_order_acquire))
      return;
    if (!ConstructRuntime(std::move(paths))) {
      app_context().QuitFromUIThread();
      return;
    }
    LaunchModule();
  };
}

void ReXApp::OnKeyDown(ui::KeyEvent& e) {
  rex::ui::ProcessKeyEvent(e);
}

void ReXApp::OnClosing(ui::UIEvent& e) {
  (void)e;
  REXLOG_INFO("Window closing, shutting down...");
  shutting_down_.store(true, std::memory_order_release);
  if (runtime_ && runtime_->kernel_state()) {
    runtime_->kernel_state()->TerminateTitle();
  }
  // Hard-exit rather than run subsystem teardown, which can deadlock on a host
  // lock still held by a straggler TerminateTitle left running. Flush (not
  // ShutdownLogging, which frees loggers a straggler may still use); the OS
  // reclaims the rest.
  REXLOG_INFO("Title terminated; hard-exiting process.");
  rex::FlushLogging();
  std::_Exit(0);
}

bool ReXApp::OnCloseRequested(ui::UIEvent& e) {
  (void)e;
  return OnWindowCloseRequested();
}

void ReXApp::OnResize(ui::UISetupEvent& e) {
  (void)e;
  if (!window_) {
    return;
  }
  OnWindowPixelSizeChanged(window_->GetActualPhysicalWidth(), window_->GetActualPhysicalHeight());
  OnWindowResized(window_->GetActualLogicalWidth(), window_->GetActualLogicalHeight());
}

void ReXApp::OnDpiChanged(ui::UISetupEvent& e) {
  (void)e;
  if (!window_) {
    return;
  }
  OnDpiScaleChanged(float(window_->GetDpi()) / float(window_->GetMediumDpi()));
}

void ReXApp::OnGotFocus(ui::UISetupEvent& e) {
  (void)e;
  OnWindowFocusChanged(true);
}

void ReXApp::OnLostFocus(ui::UISetupEvent& e) {
  (void)e;
  OnWindowFocusChanged(false);
}

void ReXApp::OnMinimized(ui::UIEvent& e) {
  (void)e;
  OnWindowMinimized();
}

void ReXApp::OnRestored(ui::UIEvent& e) {
  (void)e;
  OnWindowRestored();
}

void ReXApp::OnDestroy() {
  // Notify subclass before cleanup
  OnShutdown();

  // Unregister overlay keybinds before destroying dialogs
  rex::ui::UnregisterBind("bind_debug_overlay");
  rex::ui::UnregisterBind("bind_console");
  rex::ui::UnregisterBind("bind_settings");
  rex::ui::UnregisterBind("bind_achievements");

  // ImGui cleanup (reverse of setup)
  if (achievement_notification_listener_ != 0) {
    if (runtime_ && runtime_->kernel_state()) {
      achievements().UnregisterCallback(achievement_notification_listener_);
    }
    achievement_notification_listener_ = 0;
  }
  achievement_notification_.reset();
  achievements_overlay_.reset();
  settings_overlay_.reset();
  console_overlay_.reset();
  debug_overlay_.reset();
  if (imgui_drawer_) {
    imgui_drawer_->SetPresenterAndImmediateDrawer(nullptr, nullptr);
    imgui_drawer_.reset();
  }
  // immediate_drawer_ was already unlinked from imgui_drawer_ above. Detach it
  // from its presenter so SDK mode runs OnLeavePresenter() before disposal; in
  // detached mode the drawer never had a presenter, so SetPresenter(nullptr) is
  // a no-op.
  if (immediate_drawer_) {
    immediate_drawer_->SetPresenter(nullptr);
    immediate_drawer_.reset();
  }
  if (runtime_) {
    runtime_->set_display_window(nullptr);
    runtime_->set_imgui_drawer(nullptr);
  }
  // Window/runtime cleanup
  if (window_) {
    window_->SetPresenter(nullptr);
  }
  if (module_thread_.joinable()) {
    module_thread_.join();
  }
  if (window_) {
    window_->RemoveInputListener(this);
    window_->RemoveListener(this);
  }
  window_.reset();
  runtime_.reset();
}

void ReXApp::SetGuestFrameStats(ui::DebugOverlayDialog::FrameStatsProvider provider) {
  frame_stats_provider_ = provider;
  if (debug_overlay_) {
    debug_overlay_->SetStatsProvider(provider);
  }
}

}  // namespace rex
