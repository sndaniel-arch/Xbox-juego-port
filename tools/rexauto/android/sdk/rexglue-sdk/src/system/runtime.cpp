/**
 * @file        runtime/runtime.cpp
 * @brief       Runtime subsystem implementation
 *
 * @copyright   Copyright (c) 2026 Tom Clay <tomc@tctechstuff.com>
 *              All rights reserved.
 *
 * @license     BSD 3-Clause License
 *              See LICENSE file in the project root for full license text.
 */

#include <rex/chrono/clock.h>
#include <rex/cvar.h>
#include <rex/filesystem/devices/host_path_device.h>
#include <rex/filesystem/devices/null_device.h>
#include <rex/filesystem/devices/stfs_container_device.h>
#include <rex/filesystem/devices/xbmovie_device.h>
#include <rex/filesystem/stfs_asset.h>
#include <rex/filesystem/vfs.h>
#include <rex/logging.h>
#include <rex/perf/counter.h>
#include <rex/ppc/context.h>          // PPCFuncMapping
#include <rex/platform/exceptions.h>  // SEH exception support
#include <rex/kernel/crt/heap.h>
#include <rex/runtime.h>
#include <rex/main_android.h>
#include <mutex>
#include <rex/system/export_resolver.h>
#include <rex/system/kernel_state.h>
#include <rex/system/function_dispatcher.h>
#include <rex/system/user_module.h>
#include <rex/system/xmemory.h>
#include <rex/system/xthread.h>
#include <rex/thread.h>

REXCVAR_DEFINE_STRING(game_data_root, "", "Runtime", "Override game data path");
REXCVAR_DEFINE_STRING(user_data_root, "", "Runtime", "Override user data path");
REXCVAR_DEFINE_STRING(update_data_root, "", "Runtime", "Override update data path");
REXCVAR_DEFINE_STRING(cache_root, "", "Runtime", "Override shader cache path");
REXCVAR_DEFINE_STRING(metadata_root, "", "Runtime", "Override metadata path");

namespace rex {
#if REX_PLATFORM_ANDROID
namespace {
std::mutex g_lifecycle_mutex;
enum class LifecycleState { kNone, kSettingUp, kReady };
LifecycleState g_lifecycle_state = LifecycleState::kNone;
Runtime* g_lifecycle_runtime = nullptr;
bool g_desired_paused = false;
void ApplyPausedLocked(Runtime* runtime, bool paused) {
  if (paused) {
    if (auto* g = runtime->graphics_system()) g->Pause();
    if (auto* a = runtime->audio_system()) a->Pause();
  } else {
    if (auto* a = runtime->audio_system()) a->Resume();
    if (auto* g = runtime->graphics_system()) g->Resume();
  }
}
}  // namespace
void AndroidSetEmulationPaused(bool paused) {
  std::lock_guard<std::mutex> lock(g_lifecycle_mutex);
  g_desired_paused = paused;
  if (g_lifecycle_state == LifecycleState::kReady && g_lifecycle_runtime) {
    ApplyPausedLocked(g_lifecycle_runtime, paused);
  }
}
namespace android_lifecycle {
void OnRuntimeSetupStarted(Runtime* runtime) {
  std::lock_guard<std::mutex> lock(g_lifecycle_mutex);
  g_lifecycle_runtime = runtime;
  // R35: keep a pause desired before setup (Home during load);
  // shutdown already clears it between runtimes.
  g_lifecycle_state = LifecycleState::kSettingUp;
}
void OnRuntimeReady(Runtime* runtime) {
  std::lock_guard<std::mutex> lock(g_lifecycle_mutex);
  if (g_lifecycle_runtime != runtime) return;
  g_lifecycle_state = LifecycleState::kReady;
  if (g_desired_paused) ApplyPausedLocked(runtime, true);
}
void OnRuntimeShutdownStarted(Runtime* runtime) {
  std::lock_guard<std::mutex> lock(g_lifecycle_mutex);
  if (g_lifecycle_runtime != runtime) return;
  g_lifecycle_state = LifecycleState::kNone;
  g_desired_paused = false; // R31
  g_lifecycle_runtime = nullptr;
}
}  // namespace android_lifecycle
#endif  // REX_PLATFORM_ANDROID

// Static instance for global access
Runtime* Runtime::instance_ = nullptr;

Runtime* Runtime::instance() {
  return instance_;
}

Runtime::Runtime(const std::filesystem::path& game_data_root,
                 const std::filesystem::path& user_data_root,
                 const std::filesystem::path& update_data_root,
                 const std::filesystem::path& cache_root,
                 const std::filesystem::path& metadata_root)
    : game_data_root_(game_data_root),
      user_data_root_(user_data_root.empty() ? game_data_root : user_data_root),
      update_data_root_(update_data_root),
      cache_root_(cache_root),
      metadata_root_(metadata_root) {}

Runtime::~Runtime() {
  Shutdown();
}

std::optional<std::filesystem::path> Runtime::FindMetadataPath(
    const std::filesystem::path& relative_path) const {
  if (!metadata_root_.empty()) {
    std::filesystem::path candidate = metadata_root_ / relative_path;
    std::error_code ec;
    if (std::filesystem::exists(candidate, ec)) {
      return candidate;
    }
    return std::nullopt;
  }

  const std::filesystem::path candidates[] = {
      game_data_root_ / "metadata" / relative_path,
      game_data_root_.parent_path() / "metadata" / relative_path,
      game_data_root_ / relative_path,
  };
  for (const auto& candidate : candidates) {
    std::error_code ec;
    if (std::filesystem::exists(candidate, ec)) {
      return candidate;
    }
  }
  return std::nullopt;
}

std::optional<EmbeddedMetadataAsset> Runtime::FindEmbeddedMetadata(
    const std::filesystem::path& relative_path) const {
  return FindEmbeddedMetadataAsset(relative_path);
}

X_STATUS Runtime::Setup(RuntimeConfig config) {
  if (instance_ != nullptr) {
    REXSYS_ERROR("Runtime::Setup() called but global instance already exists");
    return X_STATUS_UNSUCCESSFUL;
  }
  instance_ = this;
#if REX_PLATFORM_ANDROID
  android_lifecycle::OnRuntimeSetupStarted(this);
#endif

  auto fail = [this](X_STATUS status, std::string_view reason) {
    REXSYS_ERROR("Runtime::Setup failed: {}", reason);
    Shutdown();
    return status;
  };

  // Initialize SEH exception support for hardware exception handling
  rex::initialize_seh();

  // Initialize clock
  chrono::Clock::set_guest_tick_frequency(50000000);
  chrono::Clock::set_guest_system_time_base(chrono::Clock::QueryHostSystemTime());
  chrono::Clock::set_guest_time_scalar(1.0);

  // Enable threading affinity configuration
  thread::EnableAffinityConfiguration();

  tool_mode_ = config.tool_mode;

  // Create memory system first
  memory_ = std::make_unique<memory::Memory>();
  if (!memory_->Initialize()) {
    return fail(X_STATUS_UNSUCCESSFUL, "memory init failed");
  }

  export_resolver_ = std::make_unique<runtime::ExportResolver>();

  function_dispatcher_ =
      std::make_unique<runtime::FunctionDispatcher>(memory_.get(), export_resolver_.get());

  // Create virtual file system
  file_system_ = std::make_unique<rex::filesystem::VirtualFileSystem>();

  // Create kernel state - this sets the global singleton
  kernel_state_ = std::make_unique<system::KernelState>(this);

  // Initialize input from injected config
  if (config.input_factory) {
    input_system_ = config.input_factory(tool_mode_);
    if (input_system_) {
      X_STATUS input_status = input_system_->Setup();
      if (XFAILED(input_status)) {
        REXSYS_WARN("Failed to initialize input system (status {:08X}) - input disabled",
                    input_status);
        input_system_.reset();
      } else {
        REXSYS_DEBUG("Input system initialized");
      }
    }
  }

  // HLE kernel modules and apps.
  if (config.kernel_init) {
    config.kernel_init(this, kernel_state_.get());
  }

  // Initialize the APU (Audio Processing Unit) from injected config
  if (config.audio_factory) {
    audio_system_ = config.audio_factory(function_dispatcher_.get());
    if (audio_system_) {
      X_STATUS audio_status = audio_system_->Setup(kernel_state_.get());
      if (XFAILED(audio_status)) {
        // R37: kernel audio entries dereference audio_system() without
        // null checks and XMA MMIO points into the decoder; continuing
        // "without audio" crashes/UAFs on first guest audio call.
        // Fail clean like GPU instead of launching a broken guest.
        audio_system_.reset();
        return fail(audio_status, "Audio system setup failed");
      } else {
        REXSYS_DEBUG("Audio system initialized");
      }
    }
  }

  // Set up VFS: game_data_root as game:/d:, update_data_root as update:
  if (!SetupVfs()) {
    return fail(X_STATUS_UNSUCCESSFUL, "VFS setup failed");
  }

  // Skip GPU initialization in tool mode (for analysis tools like codegen)
  if (tool_mode_) {
    REXSYS_DEBUG("Runtime initialized in tool mode (no GPU)");
    setup_complete_ = true;
#if REX_PLATFORM_ANDROID
    android_lifecycle::OnRuntimeReady(this);
#endif
    return X_STATUS_SUCCESS;
  }

  // Initialize GPU from injected config
  if (config.graphics) {
    graphics_system_ = std::move(config.graphics);
    bool with_presentation = (app_context_ != nullptr);
    X_STATUS gpu_status = graphics_system_->Setup(function_dispatcher_.get(), kernel_state_.get(),
                                                  app_context_, with_presentation);
    if (XFAILED(gpu_status)) {
      return fail(gpu_status, "GPU setup failed");
    }
    REXSYS_DEBUG("GPU system initialized (presentation={})", with_presentation);
  } else {
    REXSYS_DEBUG("Runtime initialized without graphics system (native rendering mode)");
  }

  REXSYS_DEBUG("Runtime initialized successfully");
  setup_complete_ = true;
#if REX_PLATFORM_ANDROID
  android_lifecycle::OnRuntimeReady(this);
#endif
  return X_STATUS_SUCCESS;
}

X_STATUS Runtime::Setup(const rex::PPCImageInfo& image_info, RuntimeConfig config) {
  X_STATUS status = Setup(std::move(config));
  if (status != X_STATUS_SUCCESS) {
    return status;
  }

  codegen_flags_ = image_info.codegen_flags;

  if (!function_dispatcher_->InitializeFunctionTable(image_info.code_base, image_info.code_size,
                                                     image_info.image_base, image_info.image_size,
                                                     /*is_entrypoint=*/true)) {
    REXSYS_ERROR("Failed to initialize function table");
    Shutdown();
    return X_STATUS_UNSUCCESSFUL;
  }

  if (image_info.func_mappings) {
    int count = 0;
    int duplicates = 0;
    int rejected = 0;
    for (int i = 0; image_info.func_mappings[i].guest != 0; ++i) {
      uint32_t guest = static_cast<uint32_t>(image_info.func_mappings[i].guest);
      auto* host = image_info.func_mappings[i].host;
      if (!host) {
        continue;
      }
      if (function_dispatcher_->GetFunction(guest)) {
        REXSYS_WARN("func_mappings: duplicate guest address {:08X}", guest);
        ++duplicates;
      }
      if (!function_dispatcher_->SetFunction(guest, host)) {
        ++rejected;
      } else {
        ++count;
      }
    }
    REXSYS_DEBUG("Registered {} recompiled functions ({} duplicates, {} rejected)", count,
                 duplicates, rejected);
    if (rejected > 0) {
      REXSYS_ERROR("PPCImageInfo registration: {} func_mappings entries rejected", rejected);
      Shutdown();
      return X_STATUS_UNSUCCESSFUL;
    }
  }

  REXSYS_DEBUG("Runtime setup complete (code: {:08X}-{:08X}, image: {:08X}-{:08X})",
               image_info.code_base, image_info.code_base + image_info.code_size,
               image_info.image_base, image_info.image_base + image_info.image_size);

  const auto& flags = image_info.codegen_flags;
  REXSYS_DEBUG(
      "Codegen config: skip_lr={} skip_msr={} ctr={} xer={} cr={} reserved={} "
      "non_argument={} non_volatile={}",
      flags.skip_lr, flags.skip_msr, flags.ctr_as_local, flags.xer_as_local, flags.cr_as_local,
      flags.reserved_as_local, flags.non_argument_as_local, flags.non_volatile_as_local);

  return X_STATUS_SUCCESS;
}

void Runtime::Shutdown() {
#if REX_PLATFORM_ANDROID
  android_lifecycle::OnRuntimeShutdownStarted(this);
#endif
  if (!instance_ && !setup_complete_ && !memory_) {
    return;
  }

  if (instance_ == this) {
    instance_ = nullptr;
  }

  // R42: stage logs localize any unbounded shutdown wait in the
  // phone log; a silent hang is undiagnosable.
  if (graphics_system_) {
    REXSYS_INFO("Runtime shutdown: graphics begin");
    graphics_system_->Shutdown();
    graphics_system_.reset();
    REXSYS_INFO("Runtime shutdown: graphics done");
  }
  if (audio_system_) {
    REXSYS_INFO("Runtime shutdown: audio begin");
    audio_system_->Shutdown();
    audio_system_.reset();
    REXSYS_INFO("Runtime shutdown: audio done");
  }
  if (input_system_) {
    REXSYS_INFO("Runtime shutdown: input begin");
    input_system_->Shutdown();
    input_system_.reset();
    REXSYS_INFO("Runtime shutdown: input done");
  }
  REXSYS_INFO("Runtime shutdown: kernel/memory begin");
  kernel_state_.reset();
  function_dispatcher_.reset();
  export_resolver_.reset();
  file_system_.reset();
  memory_.reset();
  REXSYS_INFO("Runtime shutdown: kernel/memory done");

  rex::perf::Profiler::Shutdown();
  setup_complete_ = false;
}

uint8_t* Runtime::virtual_membase() const {
  return memory_ ? memory_->virtual_membase() : nullptr;
}

bool Runtime::SetupVfs() {
  // Mount point for the game itself, whichever backend serves it.
  auto mount_path = "\\Device\\Harddisk0\\Partition1";
  bool game_mounted = false;

  // Full (official-style) builds: the game ships as an uncompressed
  // game.stfs asset inside the APK, and the app handed us its
  // AssetManager.openFd() triple (fd/offset/length) before the runtime was
  // created. Mount that STFS container directly as the game root: no copy
  // to external storage, no extraction, no duplicate 1.5 GB.
  // Behaviour notes, verified against the code:
  // - The container is read-only, exactly like the extracted tree was:
  //   SetupVfs mounted the HostPathDevice with read_only=true unless the
  //   allow_game_relative_writes cvar is set, and VirtualFileSystem::
  //   OpenFile downgrades any write open on a read-only entry to read
  //   access instead of failing. Games keep working the same way.
  // - Saves and installed content do NOT live on d:\: ContentManager is
  //   rooted at user_data_root (kernel_state.cpp), so a read-only game
  //   root changes nothing for saves.
  // - If the STFS mount fails we fall through to the historical host-path
  //   mount below, so extracted installs keep working.
  bool stfs_attempted = false;
  if (rex::filesystem::HasStfsAssetSource()) {
    stfs_attempted = true;
    auto source = rex::filesystem::TakeStfsAssetSource();
    // The device takes ownership of source.fd (closes it on destruction
    // or when mounting fails).
    auto stfs_device = std::make_unique<rex::filesystem::StfsContainerDevice>(
        mount_path, source.fd, source.base_offset, source.length);
    if (stfs_device->Initialize() && file_system_->RegisterDevice(std::move(stfs_device))) {
      file_system_->RegisterSymbolicLink("game:", mount_path);
      file_system_->RegisterSymbolicLink("d:", mount_path);
      REXSYS_DEBUG("  Mounted STFS asset (fd={}, offset={}, length={}) at {}", source.fd,
                   source.base_offset, source.length, mount_path);
      REXSYS_DEBUG("  Registered symbolic links: game:, d:");
      game_mounted = true;
    } else {
      REXSYS_ERROR(
          "Runtime::SetupVfs: Failed to mount the STFS asset, falling back to game_data_root");
    }
  }

  if (!game_mounted) {
    if (game_data_root_.empty()) {
      // (Hunt v1.4.6, A2-R6-07.) stfs_attempted covers "source delivered
      // and mount failed". StfsAssetSourceAttempted() also covers "source
      // delivery itself failed" (dup() failed in SetStfsAssetSource):
      // either way an asset-backed game was intended and nothing is
      // mounted, so this is a hard error, not the historical "no root
      // specified, skipping VFS setup" success. (android_main already
      // aborts on a failed delivery; this is the defense in depth for
      // any other caller that reaches SetupVfs without a stored source.)
      if (stfs_attempted || rex::filesystem::StfsAssetSourceAttempted()) {
        // The bundled STFS asset was supposed to be the game and its mount
        // failed: report it here instead of "succeeding" with nothing
        // mounted and failing later at LoadXexImage with a generic error.
        REXSYS_ERROR("Runtime::SetupVfs: STFS asset mount failed and no game_data_root specified");
        return false;
      }
      REXSYS_WARN("Runtime::SetupVfs: No game_data_root specified, skipping VFS setup");
      return true;
    }

    // (Hunt v1.4.6, A2-R3-16.) Non-throwing absolute()/exists(): keep the
    // path as given when it cannot be absolutized; a stat error reads as
    // "does not exist", which is the existing failure path below.
    std::error_code abs_ec;
    auto abs_game_root = std::filesystem::absolute(game_data_root_, abs_ec);
    if (abs_ec) {
      abs_game_root = game_data_root_;
    }
    std::error_code exists_ec;
    if (!std::filesystem::exists(abs_game_root, exists_ec)) {
      REXSYS_ERROR("Runtime::SetupVfs: game_data_root does not exist: {}", abs_game_root.string());
      return false;
    }

    // Mount game_data_root as \Device\Harddisk0\Partition1
    auto device = std::make_unique<rex::filesystem::HostPathDevice>(
        mount_path, abs_game_root, !REXCVAR_GET(allow_game_relative_writes));
    if (!device->Initialize()) {
      REXSYS_ERROR("Runtime::SetupVfs: Failed to initialize host path device");
      return false;
    }
    if (!file_system_->RegisterDevice(std::move(device))) {
      REXSYS_ERROR("Runtime::SetupVfs: Failed to register host path device");
      return false;
    }
    REXSYS_DEBUG("  Mounted {} at {}", abs_game_root.string(), mount_path);

    // Register symbolic links for game: and D:
    file_system_->RegisterSymbolicLink("game:", mount_path);
    file_system_->RegisterSymbolicLink("d:", mount_path);
    REXSYS_DEBUG("  Registered symbolic links: game:, d:");
  }

  // Mount update_data_root as update:\ if provided
  if (!update_data_root_.empty()) {
    // (Hunt v1.4.6, A2-R3-16.) Same non-throwing absolute()/exists() as
    // the game root above.
    std::error_code abs_ec;
    auto abs_update_root = std::filesystem::absolute(update_data_root_, abs_ec);
    if (abs_ec) {
      abs_update_root = update_data_root_;
    }
    std::error_code exists_ec;
    if (std::filesystem::exists(abs_update_root, exists_ec)) {
      auto update_mount = "\\Device\\Harddisk0\\PartitionUpdate";
      auto update_device =
          std::make_unique<rex::filesystem::HostPathDevice>(update_mount, abs_update_root, true);
      if (update_device->Initialize() && file_system_->RegisterDevice(std::move(update_device))) {
        file_system_->RegisterSymbolicLink("update:", update_mount);
        REXSYS_DEBUG("  Mounted {} at update:", abs_update_root.string());
      }
    }
  }

  // Setup NullDevice for raw HDD partition accesses
  // Cache/STFC code baked into games tries reading/writing to these
  // Using a NullDevice returns success to all IO requests, allowing games
  // to believe cache/raw disk was accessed successfully.
  // NOTE: Must be registered AFTER Partition1 so Partition1 requests don't
  // go to NullDevice (VFS resolves devices in registration order)
  auto null_paths = {std::string("\\Partition0"), std::string("\\Cache0"), std::string("\\Cache1")};
  auto null_device =
      std::make_unique<rex::filesystem::NullDevice>("\\Device\\Harddisk0", null_paths);
  if (null_device->Initialize()) {
    file_system_->RegisterDevice(std::move(null_device));
    REXSYS_DEBUG("  Registered NullDevice for \\Device\\Harddisk0\\{{Partition0,Cache0,Cache1}}");
  }

  // XbMovie video-playback device (audit C, ronda 2). PROBE ONLY, off by
  // default: the game opens `\??\xbmovie:` to play its .wmv movies, and
  // today that open always fails (see xboxkrnl_io.cpp). When the
  // `xbmovie_probe` cvar is set, register the device plus the `xbmovie:`
  // symbolic link (same RegisterDevice + RegisterSymbolicLink pattern as
  // ContentPackage in content_manager.cpp): opens then succeed and reads
  // return EOF, and every access is logged so the phone log reveals the
  // wire protocol. With the cvar off, nothing is registered and movies are
  // still skipped. (Audit D, ronda 3, D-X-C-1: the `\\??\\` strip in
  // xboxkrnl_io.cpp is now restricted to `\??\xbmovie:` AND gated on this
  // same cvar, so with the cvar off the strip never runs and video opens
  // fail exactly as they do today -- the "exactly today's" above is
  // literal again. The game binary contains no other `\??\` path.)
  if (REXCVAR_GET(xbmovie_probe)) {
    auto xbmovie_device = std::make_unique<rex::filesystem::XbMovieDevice>("\\Device\\XbMovie");
    if (xbmovie_device->Initialize() &&
        file_system_->RegisterDevice(std::move(xbmovie_device))) {
      file_system_->RegisterSymbolicLink("xbmovie:", "\\Device\\XbMovie");
      REXSYS_WARN("  Registered XbMovieDevice (PROBE: open succeeds, reads return EOF)");
    } else {
      REXSYS_ERROR("Runtime::SetupVfs: Failed to register XbMovieDevice");
    }
  }

  // NOTE: Do NOT register a device for cache: paths
  // Games handle "device not found" gracefully but don't handle actual device
  // errors (like NAME_COLLISION) well. Let cache: fail cleanly.

  return true;
}

X_STATUS Runtime::LoadXexImage(const std::string_view module_path) {
  REXSYS_DEBUG("Loading XEX image: {}", std::string(module_path));

  auto module = system::object_ref<system::UserModule>(new system::UserModule(kernel_state_.get()));
  X_STATUS status = module->LoadFromFile(module_path);
  if (XFAILED(status)) {
    REXSYS_ERROR("Runtime::LoadXexImage: Failed to load module, status {:08X}", status);
    return status;
  }

  kernel_state_->SetExecutableModule(module);
  REXSYS_DEBUG("  XEX image loaded successfully");
  return X_STATUS_SUCCESS;
}

system::object_ref<system::XThread> Runtime::PrepareModuleLaunch() {
  auto executable = kernel_state_->GetExecutableModule();
  if (!executable) {
    REXSYS_ERROR("Runtime::PrepareModuleLaunch: No executable module loaded");
    return nullptr;
  }

  auto thread = kernel_state_->PrepareModuleLaunch(executable);
  if (!thread) {
    REXSYS_ERROR("Runtime::PrepareModuleLaunch: Failed to prepare module");
    return nullptr;
  }

  REXSYS_DEBUG("  Module prepared on thread '{}'", thread->name());
  return thread;
}

system::object_ref<system::XThread> Runtime::LaunchModule() {
  auto thread = PrepareModuleLaunch();
  if (thread) {
    thread->Resume();
    REXSYS_DEBUG("  Module launched on thread '{}'", thread->name());
  }
  return thread;
}

}  // namespace rex
