/**
 ******************************************************************************
 * Xenia : Xbox 360 Emulator Research Project                                 *
 ******************************************************************************
 * Copyright 2022 Ben Vanik. All rights reserved.                             *
 * Released under the BSD license - see LICENSE in the root for more details. *
 ******************************************************************************
 *
 * @modified    Tom Clay, 2026 - Adapted for ReXGlue runtime
 */

#include <rex/audio/xma/context.h>
#include <rex/audio/xma/decoder.h>
#include <rex/cvar.h>
#include <rex/dbg.h>
#include <rex/logging.h>
#include <rex/perf/counter.h>
#include <rex/math.h>
#include <rex/memory/ring_buffer.h>
#include <rex/string/buffer.h>
#include <rex/system/function_dispatcher.h>
#include <rex/system/thread_state.h>
#include <rex/system/xthread.h>
#include <atomic>

extern "C" {
#include "libavutil/log.h"
}  // extern "C"

REXCVAR_DEFINE_BOOL(ffmpeg_verbose, false, "Audio", "Verbose FFmpeg output (debug and above)");

// As with normal Microsoft, there are like twelve different ways to access
// the audio APIs. Early games use XMA*() methods almost exclusively to touch
// decoders. Later games use XAudio*() and direct memory writes to the XMA
// structures (as opposed to the XMA* calls), meaning that we have to support
// both.
//
// The XMA*() functions just manipulate the audio system in the guest context
// and let the normal XmaDecoder handling take it, to prevent duplicate
// implementations. They can be found in xboxkrnl_audio_xma.cc
//
// XMA details:
// https://devel.nuclex.org/external/svn/directx/trunk/include/xma2defs.h
// https://github.com/gdawg/fsbext/blob/master/src/xma_header.h
//
// XAudio2 uses XMA under the covers, and seems to map with the same
// restrictions of frame/subframe/etc:
// https://msdn.microsoft.com/en-us/library/windows/desktop/microsoft.directx_sdk.xaudio2.xaudio2_buffer(v=vs.85).aspx
//
// XMA contexts are 64b in size and tight bitfields. They are in physical
// memory not usually available to games. Games will use MmMapIoSpace to get
// the 64b pointer in user memory so they can party on it. If the game doesn't
// do this, it's likely they are either passing the context to XAudio or
// using the XMA* functions.

namespace rex::audio {

namespace {
// R42: MMIO has no unregister API; once registered, Memory holds
// this decoder as context. AudioSystem must leak (not destroy) a
// decoder that ever registered, abandoned or not.
std::atomic<bool> g_xma_mmio_registered{false};
}  // namespace
bool XmaDecoderNeedsLeak() { return g_xma_mmio_registered.load(); }

XmaDecoder::XmaDecoder(runtime::FunctionDispatcher* function_dispatcher)
    : memory_(function_dispatcher->memory()), function_dispatcher_(function_dispatcher) {}

XmaDecoder::~XmaDecoder() = default;

void av_log_callback(void* avcl, int level, const char* fmt, va_list va) {
  if (!REXCVAR_GET(ffmpeg_verbose) && level > AV_LOG_WARNING) {
    return;
  }

  string::StringBuffer buff;
  buff.AppendVarargs(fmt, va);
  auto msg = buff.to_string_view();

  switch (level) {
    case AV_LOG_ERROR:
      REXAPU_ERROR("ffmpeg: {}", msg);
      break;
    case AV_LOG_WARNING:
      REXAPU_WARN("ffmpeg: {}", msg);
      break;
    case AV_LOG_INFO:
      REXAPU_INFO("ffmpeg: {}", msg);
      break;
    case AV_LOG_VERBOSE:
    case AV_LOG_DEBUG:
    default:
      REXAPU_DEBUG("ffmpeg: {}", msg);
      break;
  }
}

X_STATUS XmaDecoder::Setup(system::KernelState* kernel_state) {
  // Setup ffmpeg logging callback
  av_log_set_callback(av_log_callback);

  if (worker_thread_ || context_data_first_ptr_) return X_STATUS_UNSUCCESSFUL; // R41 before MMIO
  // Register APU/XMA MMIO handlers
  // XMA registers are at 0x7FEA0000-0x7FEAFFFF
  // R37: unchecked registration = unhandled guest fault on first MMIO.
  if (!memory()->AddVirtualMappedRange(
          0x7FEA0000,  // base address
          0xFFFF0000,  // mask
          0x0000FFFF,  // size (64KB)
          this,        // context (XmaDecoder*)
          reinterpret_cast<runtime::MMIOReadCallback>(MMIOReadRegisterThunk),
          reinterpret_cast<runtime::MMIOWriteCallback>(MMIOWriteRegisterThunk))) {
    return X_STATUS_UNSUCCESSFUL;
  }
  g_xma_mmio_registered.store(true); // R42 context lifetime
  REXAPU_DEBUG("XMA: Registered MMIO handlers at 0x7FEA0000-0x7FEAFFFF");

  // Setup XMA context data.
  // The Xbox 360 kernel allocates the contexts with X_PAGE_NOCACHE |
  // X_PAGE_READWRITE and writes MmGetPhysicalAddress for the address to the
  // register.
  context_data_first_ptr_ = memory()->SystemHeapAlloc(sizeof(XMA_CONTEXT_DATA) * kContextCount, 256,
                                                      memory::kSystemHeapPhysical);
  if (!context_data_first_ptr_) {  // R37 contexts at guest_ptr 0 = corruption
    return X_STATUS_NO_MEMORY;
  }
  context_data_last_ptr_ = context_data_first_ptr_ + (sizeof(XMA_CONTEXT_DATA) * kContextCount - 1);
  register_file_[XmaRegister::ContextArrayAddress] =
      memory()->GetPhysicalAddress(context_data_first_ptr_);

  // Setup XMA contexts.
  for (size_t i = 0; i < kContextCount; ++i) {
    uint32_t guest_ptr = context_data_first_ptr_ + i * sizeof(XMA_CONTEXT_DATA);
    XmaContext& context = contexts_[i];
    if (context.Setup(i, memory(), guest_ptr)) {
      assert_always();
    }
  }
  register_file_[XmaRegister::NextContextIndex] = 1;
  context_bitmap_.Resize(kContextCount);

  worker_running_ = true;
  work_event_ = rex::thread::Event::CreateAutoResetEvent(false);
  if (!work_event_) { worker_running_ = false; return X_STATUS_NO_MEMORY; } // R42 release assert is no-op
  worker_thread_ = system::object_ref<system::XHostThread>(
      new system::XHostThread(kernel_state, 128 * 1024, 0, [this]() {
        WorkerThreadMain();
        return 0;
      }));
  worker_thread_->set_name("XMA Decoder");

  if (XFAILED(worker_thread_->Create())) {
    worker_running_ = false; worker_thread_.reset(); return X_STATUS_NO_MEMORY;
  }
  return X_STATUS_SUCCESS;
}

void XmaDecoder::WorkerThreadMain() {
  while (worker_running_) {
    // Okay, let's loop through XMA contexts to find ones we need to decode!
    bool did_work = false;
    for (uint32_t n = 0; n < kContextCount && worker_running_; n++) {
      XmaContext& context = contexts_[n];
      bool worked = context.Work();
      if (worked) {
        context.SignalWorkDone();
        PROFILE_XMA_FRAME_DECODED();
      }
      did_work = did_work || worked;
    }

    if (paused_) {
      pause_fence_.Signal();
      resume_fence_.Wait();
    }

    if (did_work) {
      continue;
    }
    // No work done this iteration, block until signaled.
    rex::thread::Wait(work_event_.get(), false);
  }
}

void XmaDecoder::Shutdown() {
  if (!worker_thread_) {
    // R40 partial Setup still owns context heap.
    if (context_data_first_ptr_) { memory()->SystemHeapFree(context_data_first_ptr_); context_data_first_ptr_=0; context_data_last_ptr_=0; }
    return;
  }

  worker_running_ = false;

  if (work_event_) {
    work_event_->Set();
  }

  if (paused_) {
    Resume();
  }

  // Wait up to 2 seconds for worker thread to exit gracefully.
  auto result = rex::thread::Wait(worker_thread_->thread(), false, std::chrono::milliseconds(2000));
  const bool worker_exited = (result == rex::thread::WaitResult::kSuccess); // R40 kFailed != exited
  if (!worker_exited) {
    REXAPU_WARN("XMA: Worker thread did not exit within 2s, abandoning");
  }
  // R41: if abandoned, keep worker_thread_ so a second Shutdown
  // retries the wait instead of freeing the context heap under it.
  if (worker_exited) worker_thread_.reset();

  // (Hunt v1.4.6 ronda 4, A4-R4-05.) When the worker did not exit, it may
  // still be inside XmaContext::Work() reading the context heap through
  // TranslateVirtual(guest_ptr()). Freeing that heap here would hand it
  // freed memory (UAF in the audio thread during shutdown). Leak it
  // deliberately instead: the process is shutting down (the quit path
  // _Exit(0)s right after), and the block is small (320 x 64 B). The
  // pointers are left intact so a late GetContextId still bounds-checks
  // against the live range. A decoder abandoned this way must not be
  // re-Setup; no caller does — Setup runs once per process.
  if (worker_exited) {
    if (context_data_first_ptr_) {
      memory()->SystemHeapFree(context_data_first_ptr_);
    }

    context_data_first_ptr_ = 0;
    context_data_last_ptr_ = 0;
  }
}

int XmaDecoder::GetContextId(uint32_t guest_ptr) {
  static_assert_size(XMA_CONTEXT_DATA, 64);
  if (guest_ptr < context_data_first_ptr_ || guest_ptr > context_data_last_ptr_) {
    return -1;
  }
  assert_zero(guest_ptr & 0x3F);
  return (guest_ptr - context_data_first_ptr_) >> 6;
}

uint32_t XmaDecoder::AllocateContext() {
  size_t index = context_bitmap_.Acquire();
  if (index == -1) {
    // Out of contexts.
    return 0;
  }

  XmaContext& context = contexts_[index];
  assert_false(context.is_allocated());
  context.set_is_allocated(true);
  return context.guest_ptr();
}

void XmaDecoder::ReleaseContext(uint32_t guest_ptr) {
  auto context_id = GetContextId(guest_ptr);
  // (Hunt v1.4.6 ronda 4, A4-R4-07.) assert_true is a no-op in Release:
  // an out-of-range guest pointer makes GetContextId return -1 and the
  // code below indexed contexts_[-1]. Fail cleanly instead; the only
  // caller (XMAReleaseContext) ignores the return, and a context the
  // guest never allocated is simply not released.
  if (context_id < 0) {
    REXAPU_WARN("XMA: ReleaseContext called with out-of-range context {:08X}", guest_ptr);
    return;
  }
  assert_true(context_id >= 0);

  XmaContext& context = contexts_[context_id];
  assert_true(context.is_allocated());
  context.Release();
  context_bitmap_.Release(context_id);
}

bool XmaDecoder::BlockOnContext(uint32_t guest_ptr, bool poll) {
  auto context_id = GetContextId(guest_ptr);
  // (Hunt v1.4.6 ronda 4, A4-R4-07.) Same -1 guard as ReleaseContext:
  // XMADisableContext treats false as X_E_FALSE, which is the honest
  // answer for a context that does not exist.
  if (context_id < 0) {
    REXAPU_WARN("XMA: BlockOnContext called with out-of-range context {:08X}", guest_ptr);
    return false;
  }
  assert_true(context_id >= 0);

  XmaContext& context = contexts_[context_id];
  return context.Block(poll);
}

uint32_t XmaDecoder::ReadRegister(uint32_t addr) {
  auto r = (addr & 0xFFFF) / 4;

  if (r >= XmaRegisterFile::kRegisterCount) return 0; // R39 OOB guard (assert is no-op in Release)

  switch (r) {
    case XmaRegister::ContextArrayAddress:
      break;
    case XmaRegister::CurrentContextIndex: {
      // 0606h (1818h) is rotating context processing # set to hardware ID of
      // context being processed.
      // If bit 200h is set, the locking code will possibly collide on hardware
      // IDs and error out, so we should never set it (I think?).
      uint32_t& current_context_index = register_file_[XmaRegister::CurrentContextIndex];
      uint32_t& next_context_index = register_file_[XmaRegister::NextContextIndex];
      // To prevent games from seeing a stuck XMA context, return a rotating
      // number.
      current_context_index = next_context_index;
      next_context_index = (next_context_index + 1) % kContextCount;
      break;
    }
    default:
      const auto register_info = register_file_.GetRegisterInfo(r);
      if (register_info) {
        REXAPU_DEBUG("XMA: Read from unhandled register ({:04X}, {})", r, register_info->name);
      } else {
        REXAPU_DEBUG("XMA: Read from unknown register ({:04X})", r);
      }
      break;
  }

  return rex::byte_swap(register_file_[r]);
}

void XmaDecoder::WriteRegister(uint32_t addr, uint32_t value) {
  SCOPE_profile_cpu_f("apu");

  uint32_t r = (addr & 0xFFFF) / 4;
  value = rex::byte_swap(value);

  if (r >= XmaRegisterFile::kRegisterCount) return; // R39 OOB guard
  register_file_[r] = value;

  if (r >= XmaRegister::Context0Kick && r <= XmaRegister::Context9Kick) {
    // Context kick command.
    // This will kick off the given hardware contexts.
    // Basically, this kicks the SPU and says "hey, decode that audio!"
    // XMAEnableContext

    // The context ID is a bit in the range of the entire context array.
    uint32_t base_context_id = (r - XmaRegister::Context0Kick) * 32;
    uint32_t kicked_value = value;
    for (int i = 0; value && i < 32; ++i, value >>= 1) {
      if (value & 1) {
        uint32_t context_id = base_context_id + i;
        auto& context = contexts_[context_id];
        context.Enable();
      }
    }
    // Decode inline. waiting on the worker sweep stalls the realtime
    // audio thread 50-100ms during kick bursts.
    for (int i = 0; kicked_value && i < 32; ++i, kicked_value >>= 1) {
      if (kicked_value & 1) {
        uint32_t context_id = base_context_id + i;
        auto& context = contexts_[context_id];
        if (context.Work()) {
          context.SignalWorkDone();
        }
      }
    }
    if (work_event_) work_event_->Set(); // R39 MMIO before Setup created it
  } else if (r >= XmaRegister::Context0Lock && r <= XmaRegister::Context9Lock) {
    // Context lock command.
    // This requests a lock by flagging the context.
    // XMADisableContext
    uint32_t base_context_id = (r - XmaRegister::Context0Lock) * 32;
    for (int i = 0; value && i < 32; ++i, value >>= 1) {
      if (value & 1) {
        uint32_t context_id = base_context_id + i;
        auto& context = contexts_[context_id];
        context.Disable();
        // [XMA fix] Added Block(false) after Disable(). Without this, the game
        // could call XMADisableContext and start modifying the context struct
        // while a decode was still in progress on the worker thread. Block()
        // waits for the context mutex to be free (poll=false means wait, not spin).
        context.Block(false);
      }
    }
    // Signal the decoder thread to start processing.
    // work_event_->Set();
  } else if (r >= XmaRegister::Context0Clear && r <= XmaRegister::Context9Clear) {
    // Context clear command.
    // This will reset the given hardware contexts.
    uint32_t base_context_id = (r - XmaRegister::Context0Clear) * 32;
    for (int i = 0; value && i < 32; ++i, value >>= 1) {
      if (value & 1) {
        uint32_t context_id = base_context_id + i;
        XmaContext& context = contexts_[context_id];
        context.Clear();
      }
    }
  } else {
    // 0601h (1804h) is written to with 0x02000000 and 0x03000000 around a lock
    // operation
    switch (r) {
      default: {
        const auto register_info = register_file_.GetRegisterInfo(r);
        if (register_info) {
          REXAPU_DEBUG("XMA: Write to unhandled register ({:04X}, {}): {:08X}", r,
                       register_info->name, value);
        } else {
          REXAPU_DEBUG("XMA: Write to unknown register ({:04X}): {:08X}", r, value);
        }
        break;
      }
#pragma warning(suppress : 4065)
    }
  }
}

void XmaDecoder::Pause() {
  if (paused_) {
    return;
  }
  // (Hunt v1.4.6 ronda 3, A4-R3-01.) Same shape as AudioSystem::Pause:
  // work_event_ is null and no worker exists before Setup(), so the old
  // unguarded pause_fence_.Wait() hung forever. No worker yet: no-op
  // without setting paused_, or the worker would start parked.
  if (!worker_thread_ || !worker_running_) {
    return;
  }
  // (Hunt v1.4.6 ronda 4, A4-R4-06.) Drain a stale resume signal before
  // parking: Resume() signals resume_fence_ even when the worker has not
  // reached its park point yet (pause -> resume -> pause in quick
  // succession), and Fence has no Reset() — the sticky signal would make
  // the Wait() below return at once and skip this park. TryConsume only
  // takes a signal no waiter has registered for; if the worker is already
  // parked it consumes the signal itself and re-parks (paused_ is set).
  // Pause/Resume are driven by the SDL lifecycle on one thread, so no
  // Resume can land between the drain and the paused_ store below.
  resume_fence_.TryConsume();
  pause_fence_.TryConsume(); // R36 stale late signal
  paused_ = true;

  if (work_event_) {
    work_event_->Set();
  }
  // (A4-R3-02.) Bounded wait: the worker may be inside XmaContext::Work()
  // (FFmpeg decode). On timeout paused_ stays set, so the worker parks at
  // the top of its next loop iteration and Resume() (resume_fence_) unparks
  // it; the caller returns instead of hanging the UI thread.
  if (!pause_fence_.WaitFor(std::chrono::milliseconds(1000))) {
    REXAPU_WARN("XmaDecoder::Pause: worker did not park within 1000 ms; continuing paused");
  }
}

void XmaDecoder::Resume() {
  if (!paused_) {
    return;
  }
  paused_ = false;

  resume_fence_.Signal();
}

}  // namespace rex::audio
