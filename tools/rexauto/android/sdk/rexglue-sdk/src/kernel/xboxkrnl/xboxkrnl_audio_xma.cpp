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

// Disable warnings about unused parameters for kernel functions
#pragma GCC diagnostic ignored "-Wunused-parameter"

#include <cstring>

#include <rex/assert.h>
#include <rex/audio/audio_system.h>
#include <rex/audio/xma/decoder.h>
#include <rex/kernel/xboxkrnl/private.h>
#include <rex/logging.h>
#include <rex/hook.h>
#include <rex/types.h>
#include <rex/runtime.h>
#include <rex/system/kernel_state.h>
#include <rex/system/xtypes.h>

namespace rex::kernel::xboxkrnl {
using namespace rex::system;

using rex::audio::XMA_CONTEXT_DATA;

// (Hunt v1.4.6, ronda 7, A3-R7-06.) TranslateVirtual never validates
// and never returns null, so a guest pointer + length that runs past
// the end of the mapping SIGSEGVs the host on the memcpy/read/write.
// Same heap validation as A3-R4-09 (see xam_net.cpp for the full
// comment), copied here because this file had no range helper at all:
// reject a range that wraps past 4 GiB, starts or ends outside any
// heap, or spans heaps of different kinds (or two physical heaps);
// inside a single heap, require the pages to be accessible (read/write
// for a destination, readable for a source).
static bool GuestRangeAccessible(uint32_t guest_address, size_t length, bool writable) {
  if (!length) {
    return true;
  }
  if (length > UINT32_MAX - guest_address) {
    return false;
  }
  uint32_t high_address = guest_address + static_cast<uint32_t>(length) - 1;
  rex::memory::BaseHeap* start_heap = REX_KERNEL_MEMORY()->LookupHeap(guest_address);
  rex::memory::BaseHeap* end_heap = REX_KERNEL_MEMORY()->LookupHeap(high_address);
  if (!start_heap || !end_heap) {
    return false;
  }
  bool start_physical =
      start_heap->heap_type() == rex::memory::HeapType::kGuestPhysical;
  bool end_physical =
      end_heap->heap_type() == rex::memory::HeapType::kGuestPhysical;
  if (start_physical != end_physical || (start_physical && start_heap != end_heap)) {
    return false;
  }
  if (start_heap == end_heap) {
    auto access = start_heap->QueryRangeAccess(guest_address, high_address);
    if (start_physical) {
      return access == rex::memory::PageAccess::kReadWrite;
    }
    return writable ? access == rex::memory::PageAccess::kReadWrite
                    : access != rex::memory::PageAccess::kNoAccess;
  }
  // (Hunt v1.4.6, ronda 8, A3-R8-13.) The range straddles a heap
  // boundary -- legitimate allocations never do (each allocation
  // lives in a single heap) -- and the old code returned true here
  // without checking anything, so a buffer whose first page is
  // uncommitted or NoAccess sailed through every GuestRange* check.
  // Validate both ends instead: the tail of the start heap and the
  // head of the end heap, with the same read/write rule as above.
  // (Hunt v1.4.6, ronda 9, A3-R9-10.) A range spanning more than
  // two heaps is rejected outright below: the middle heap would
  // otherwise go unchecked, and no legitimate range spans even
  // one boundary (see the R8-13 comment above).
  auto range_ok = [&](rex::memory::PageAccess access) {
    if (start_physical) {
      return access == rex::memory::PageAccess::kReadWrite;
    }
    return writable ? access == rex::memory::PageAccess::kReadWrite
                    : access != rex::memory::PageAccess::kNoAccess;
  };
  uint32_t start_heap_end = start_heap->heap_base() + start_heap->heap_size() - 1;
  // (Hunt v1.4.6, ronda 9, A3-R9-10.) The heap right after the start
  // heap must be the end heap: anything else means the range spans
  // three or more heaps (or a gap in the heap map) and the middle heap
  // would go unchecked. Reject outright instead of validating only
  // the two ends.
  if (REX_KERNEL_MEMORY()->LookupHeap(start_heap_end + 1) != end_heap) {
    return false;
  }
  return range_ok(start_heap->QueryRangeAccess(guest_address, start_heap_end)) &&
         range_ok(end_heap->QueryRangeAccess(end_heap->heap_base(), high_address));
}

static bool GuestRangeReadable(uint32_t guest_address, size_t length) {
  return GuestRangeAccessible(guest_address, length, false);
}

static bool GuestRangeWritable(uint32_t guest_address, size_t length) {
  return GuestRangeAccessible(guest_address, length, true);
}


// See audio_system.cc for implementation details.
//
// XMA details:
// https://devel.nuclex.org/external/svn/directx/trunk/include/xma2defs.h
// https://github.com/gdawg/fsbext/blob/master/src/xma_header.h
//
// XMA is undocumented, but the methods are pretty simple.
// Games do this sequence to decode (now):
//   (not sure we are setting buffer validity/offsets right)
// d> XMACreateContext(20656800)
// d> XMAIsInputBuffer0Valid(000103E0)
// d> XMAIsInputBuffer1Valid(000103E0)
// d> XMADisableContext(000103E0, 0)
// d> XMABlockWhileInUse(000103E0)
// d> XMAInitializeContext(000103E0, 20008810)
// d> XMASetOutputBufferValid(000103E0)
// d> XMASetInputBuffer0Valid(000103E0)
// d> XMAEnableContext(000103E0)
// d> XMAGetOutputBufferWriteOffset(000103E0)
// d> XMAGetOutputBufferReadOffset(000103E0)
// d> XMAIsOutputBufferValid(000103E0)
// d> XMAGetOutputBufferReadOffset(000103E0)
// d> XMAGetOutputBufferWriteOffset(000103E0)
// d> XMAIsInputBuffer0Valid(000103E0)
// d> XMAIsInputBuffer1Valid(000103E0)
// d> XMAIsInputBuffer0Valid(000103E0)
// d> XMAIsInputBuffer1Valid(000103E0)
// d> XMAReleaseContext(000103E0)
//
// XAudio2 uses XMA under the covers, and seems to map with the same
// restrictions of frame/subframe/etc:
// https://msdn.microsoft.com/en-us/library/windows/desktop/microsoft.directx_sdk.xaudio2.xaudio2_buffer(v=vs.85).aspx

u32 XMACreateContext_entry(mapped_u32 context_out_ptr) {
  // (Audit A3, ronda 6, R6-06.) A NULL context_out_ptr used to write
  // the context id to guest address 0 — before the NO_MEMORY check.
  if (!context_out_ptr) {
    return X_STATUS_INVALID_PARAMETER;
  }
  // (Hunt v1.4.6, ronda 20, A3-R20-05.) The NULL check above does not
  // cover a non-NULL wild pointer: *context_out_ptr is written below
  // with no range validation (same class as A3-R9-02/R10-09, which
  // fixed the same hole in ~15 other 4-byte out-params; this entry
  // was missed). The XMA entries around it all validate their
  // pointers (A3-R7-06/A3-R8-07).
  if (!GuestRangeWritable(context_out_ptr.guest_address(), sizeof(uint32_t))) {
    return X_STATUS_INVALID_PARAMETER;
  }

  REXKRNL_NOISY_DEBUG("XMACreateContext called!");
  auto xma_decoder =
      static_cast<audio::AudioSystem*>(REX_KERNEL_STATE()->emulator()->audio_system())
          ->xma_decoder();
  uint32_t context_ptr = xma_decoder->AllocateContext();
  *context_out_ptr = context_ptr;
  if (!context_ptr) {
    return X_STATUS_NO_MEMORY;
  }
  return X_STATUS_SUCCESS;
}

u32 XMAReleaseContext_entry(mapped_void context_ptr) {
  auto xma_decoder =
      static_cast<audio::AudioSystem*>(REX_KERNEL_STATE()->emulator()->audio_system())
          ->xma_decoder();
  xma_decoder->ReleaseContext(context_ptr.guest_address());
  return 0;
}

void StoreXmaContextIndexedRegister(system::KernelState* kernel_state, uint32_t base_reg,
                                    uint32_t context_ptr) {
  auto xma_decoder =
      static_cast<audio::AudioSystem*>(kernel_state->emulator()->audio_system())->xma_decoder();
  // (Hunt v1.4.6, ronda 32, A3-R32-03.) Every other XMA entry
  // validates its context (R8-07), but XMAEnableContext /
  // XMADisableContext call this with the guest-controlled
  // context_ptr unchecked, and XMAInitializeContext only checks
  // the range is writable -- a virtual (non-physical) address
  // passes that, too. A bad pointer made GetPhysicalAddress return
  // UINT32_MAX (or a physical address below the context array),
  // so hw_index wrapped to a huge value and WriteRegister -- which
  // masks its address to 16 bits -- set one stray bit in some
  // register, kicking or locking an arbitrary real context. The
  // decoder's context array holds 320 contexts (10 kick/lock
  // register groups x 32; XmaDecoder::kContextCount, private, so
  // the bound is spelled out here); reject anything outside it,
  // and anything with no physical address at all. Legitimate
  // contexts come from XMACreateContext (AllocateContext), so
  // this changes no live behaviour. (ReleaseContext /
  // BlockOnContext already guard the same way via GetContextId,
  // R4-07; GetContextId is protected, hence the arithmetic guard
  // here instead of calling it.)
  uint32_t context_physical_address = REX_KERNEL_MEMORY()->GetPhysicalAddress(context_ptr);
  if (context_physical_address == UINT32_MAX) {
    return;
  }
  uint32_t context_array_physical_address = xma_decoder->context_array_ptr();
  if (context_physical_address < context_array_physical_address) {
    return;
  }
  uint32_t hw_index = (context_physical_address - context_array_physical_address) /
                      sizeof(XMA_CONTEXT_DATA);
  constexpr uint32_t kXmaContextCount = 320;
  if (hw_index >= kXmaContextCount) {
    return;
  }
  uint32_t reg_num = base_reg + (hw_index >> 5) * 4;
  uint32_t reg_value = 1 << (hw_index & 0x1F);
  xma_decoder->WriteRegister(reg_num, rex::byte_swap(reg_value));
}

struct XMA_LOOP_DATA {
  rex::be<uint32_t> loop_start;
  rex::be<uint32_t> loop_end;
  uint8_t loop_count;
  uint8_t loop_subframe_end;
  uint8_t loop_subframe_skip;
};
static_assert_size(XMA_LOOP_DATA, 12);

struct XMA_CONTEXT_INIT {
  rex::be<uint32_t> input_buffer_0_ptr;
  rex::be<uint32_t> input_buffer_0_packet_count;
  rex::be<uint32_t> input_buffer_1_ptr;
  rex::be<uint32_t> input_buffer_1_packet_count;
  rex::be<uint32_t> input_buffer_read_offset;
  rex::be<uint32_t> output_buffer_ptr;
  rex::be<uint32_t> output_buffer_block_count;
  rex::be<uint32_t> work_buffer;
  rex::be<uint32_t> subframe_decode_count;
  rex::be<uint32_t> channel_count;
  rex::be<uint32_t> sample_rate;
  XMA_LOOP_DATA loop_data;
};
static_assert_size(XMA_CONTEXT_INIT, 56);

u32 XMAInitializeContext_entry(mapped_void context_ptr, ppc_ptr_t<XMA_CONTEXT_INIT> context_init) {
  // (Hunt v1.4.6, ronda 7, A3-R7-06.) context_init (56 bytes) is read
  // throughout and context_ptr is memsets to sizeof(XMA_CONTEXT_DATA)
  // below; neither had even a NULL-check (the sister
  // XMACreateContext_entry does guard its out-param, R6-06).
  if (!context_ptr || !context_init ||
      !GuestRangeWritable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA)) ||
      !GuestRangeReadable(context_init.guest_address(), sizeof(XMA_CONTEXT_INIT))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  // Input buffers may be null (buffer 1 in 415607D4).
  // Convert to host endianness.
  uint32_t input_buffer_0_guest_ptr = context_init->input_buffer_0_ptr;
  uint32_t input_buffer_0_physical_address = 0;
  if (input_buffer_0_guest_ptr) {
    input_buffer_0_physical_address =
        REX_KERNEL_MEMORY()->GetPhysicalAddress(input_buffer_0_guest_ptr);
    // Xenia-specific safety check.
    assert_true(input_buffer_0_physical_address != UINT32_MAX);
    if (input_buffer_0_physical_address == UINT32_MAX) {
      REXKRNL_ERROR("XMAInitializeContext: Invalid input buffer 0 virtual address {:08X}",
                    input_buffer_0_guest_ptr);
      return X_E_FALSE;
    }
  }
  uint32_t input_buffer_1_guest_ptr = context_init->input_buffer_1_ptr;
  uint32_t input_buffer_1_physical_address = 0;
  if (input_buffer_1_guest_ptr) {
    input_buffer_1_physical_address =
        REX_KERNEL_MEMORY()->GetPhysicalAddress(input_buffer_1_guest_ptr);
    assert_true(input_buffer_1_physical_address != UINT32_MAX);
    if (input_buffer_1_physical_address == UINT32_MAX) {
      REXKRNL_ERROR("XMAInitializeContext: Invalid input buffer 1 virtual address {:08X}",
                    input_buffer_1_guest_ptr);
      return X_E_FALSE;
    }
  }
  uint32_t output_buffer_guest_ptr = context_init->output_buffer_ptr;
  assert_not_zero(output_buffer_guest_ptr);
  uint32_t output_buffer_physical_address =
      REX_KERNEL_MEMORY()->GetPhysicalAddress(output_buffer_guest_ptr);
  assert_true(output_buffer_physical_address != UINT32_MAX);
  if (output_buffer_physical_address == UINT32_MAX) {
    REXKRNL_ERROR("XMAInitializeContext: Invalid output buffer virtual address {:08X}",
                  output_buffer_guest_ptr);
    return X_E_FALSE;
  }

  std::memset(context_ptr, 0, sizeof(XMA_CONTEXT_DATA));

  XMA_CONTEXT_DATA context(context_ptr);

  context.input_buffer_0_ptr = input_buffer_0_physical_address;
  context.input_buffer_0_packet_count = context_init->input_buffer_0_packet_count;
  context.input_buffer_1_ptr = input_buffer_1_physical_address;
  context.input_buffer_1_packet_count = context_init->input_buffer_1_packet_count;
  context.input_buffer_read_offset = context_init->input_buffer_read_offset;
  context.output_buffer_ptr = output_buffer_physical_address;
  context.output_buffer_block_count = context_init->output_buffer_block_count;

  // context.work_buffer = context_init->work_buffer;  // ?
  context.subframe_decode_count = context_init->subframe_decode_count;
  context.is_stereo = context_init->channel_count >= 1;
  context.sample_rate = context_init->sample_rate;

  context.loop_start = context_init->loop_data.loop_start;
  context.loop_end = context_init->loop_data.loop_end;
  context.loop_count = context_init->loop_data.loop_count;
  context.loop_subframe_end = context_init->loop_data.loop_subframe_end;
  context.loop_subframe_skip = context_init->loop_data.loop_subframe_skip;

  context.Store(context_ptr);

  StoreXmaContextIndexedRegister(REX_KERNEL_STATE(), 0x1A80, context_ptr.guest_address());

  return 0;
}

u32 XMASetLoopData_entry(mapped_void context_ptr, ppc_ptr_t<XMA_CONTEXT_DATA> loop_data) {
  // (Hunt v1.4.6, ronda 7, A3-R7-06.) The XMA_CONTEXT_DATA ctor reads
  // the whole 64-byte context and loop_data is read for its loop
  // fields; neither pointer had a NULL-check.
  if (!context_ptr || !loop_data ||
      !GuestRangeWritable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA)) ||
      !GuestRangeReadable(loop_data.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  XMA_CONTEXT_DATA context(context_ptr);

  context.loop_start = loop_data->loop_start;
  context.loop_end = loop_data->loop_end;
  context.loop_count = loop_data->loop_count;
  context.loop_subframe_end = loop_data->loop_subframe_end;
  context.loop_subframe_skip = loop_data->loop_subframe_skip;

  context.Store(context_ptr);

  return 0;
}

u32 XMAGetInputBufferReadOffset_entry(mapped_void context_ptr) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context; validate it first,
  // like XMAInitializeContext (A3-R7-06). A getter on an
  // invalid context reads as 0.
  if (!context_ptr ||
      !GuestRangeReadable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return 0;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  return context.input_buffer_read_offset;
}

u32 XMASetInputBufferReadOffset_entry(mapped_void context_ptr, u32 value) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context and Store writes
  // it back; validate it first, like XMAInitializeContext
  // (A3-R7-06).
  if (!context_ptr ||
      !GuestRangeWritable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  context.input_buffer_read_offset = value;
  context.Store(context_ptr);

  return 0;
}

u32 XMASetInputBuffer0_entry(mapped_void context_ptr, mapped_void buffer, u32 packet_count) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context and Store writes
  // it back; validate it first, like XMAInitializeContext
  // (A3-R7-06).
  if (!context_ptr ||
      !GuestRangeWritable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  uint32_t buffer_physical_address =
      REX_KERNEL_MEMORY()->GetPhysicalAddress(buffer.guest_address());
  assert_true(buffer_physical_address != UINT32_MAX);
  if (buffer_physical_address == UINT32_MAX) {
    // Xenia-specific safety check.
    REXKRNL_ERROR("XMASetInputBuffer0: Invalid buffer virtual address {:08X}",
                  buffer.guest_address());
    return X_E_FALSE;
  }

  XMA_CONTEXT_DATA context(context_ptr);

  context.input_buffer_0_ptr = buffer_physical_address;
  context.input_buffer_0_packet_count = packet_count;

  context.Store(context_ptr);

  return 0;
}

u32 XMAIsInputBuffer0Valid_entry(mapped_void context_ptr) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context; validate it first,
  // like XMAInitializeContext (A3-R7-06). A getter on an
  // invalid context reads as 0.
  if (!context_ptr ||
      !GuestRangeReadable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return 0;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  return context.input_buffer_0_valid;
}

u32 XMASetInputBuffer0Valid_entry(mapped_void context_ptr) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context and Store writes
  // it back; validate it first, like XMAInitializeContext
  // (A3-R7-06).
  if (!context_ptr ||
      !GuestRangeWritable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  context.input_buffer_0_valid = 1;
  context.Store(context_ptr);

  return 0;
}

u32 XMASetInputBuffer1_entry(mapped_void context_ptr, mapped_void buffer, u32 packet_count) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context and Store writes
  // it back; validate it first, like XMAInitializeContext
  // (A3-R7-06).
  if (!context_ptr ||
      !GuestRangeWritable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  uint32_t buffer_physical_address =
      REX_KERNEL_MEMORY()->GetPhysicalAddress(buffer.guest_address());
  assert_true(buffer_physical_address != UINT32_MAX);
  if (buffer_physical_address == UINT32_MAX) {
    // Xenia-specific safety check.
    REXKRNL_ERROR("XMASetInputBuffer1: Invalid buffer virtual address {:08X}",
                  buffer.guest_address());
    return X_E_FALSE;
  }

  XMA_CONTEXT_DATA context(context_ptr);

  context.input_buffer_1_ptr = buffer_physical_address;
  context.input_buffer_1_packet_count = packet_count;

  context.Store(context_ptr);

  return 0;
}

u32 XMAIsInputBuffer1Valid_entry(mapped_void context_ptr) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context; validate it first,
  // like XMAInitializeContext (A3-R7-06). A getter on an
  // invalid context reads as 0.
  if (!context_ptr ||
      !GuestRangeReadable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return 0;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  return context.input_buffer_1_valid;
}

u32 XMASetInputBuffer1Valid_entry(mapped_void context_ptr) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context and Store writes
  // it back; validate it first, like XMAInitializeContext
  // (A3-R7-06).
  if (!context_ptr ||
      !GuestRangeWritable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  context.input_buffer_1_valid = 1;
  context.Store(context_ptr);

  return 0;
}

u32 XMAIsOutputBufferValid_entry(mapped_void context_ptr) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context; validate it first,
  // like XMAInitializeContext (A3-R7-06). A getter on an
  // invalid context reads as 0.
  if (!context_ptr ||
      !GuestRangeReadable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return 0;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  return context.output_buffer_valid;
}

u32 XMASetOutputBufferValid_entry(mapped_void context_ptr) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context and Store writes
  // it back; validate it first, like XMAInitializeContext
  // (A3-R7-06).
  if (!context_ptr ||
      !GuestRangeWritable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  context.output_buffer_valid = 1;
  context.Store(context_ptr);

  return 0;
}

u32 XMAGetOutputBufferReadOffset_entry(mapped_void context_ptr) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context; validate it first,
  // like XMAInitializeContext (A3-R7-06). A getter on an
  // invalid context reads as 0.
  if (!context_ptr ||
      !GuestRangeReadable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return 0;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  return context.output_buffer_read_offset;
}

u32 XMASetOutputBufferReadOffset_entry(mapped_void context_ptr, u32 value) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context and Store writes
  // it back; validate it first, like XMAInitializeContext
  // (A3-R7-06).
  if (!context_ptr ||
      !GuestRangeWritable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  context.output_buffer_read_offset = value;
  context.Store(context_ptr);

  return 0;
}

u32 XMAGetOutputBufferWriteOffset_entry(mapped_void context_ptr) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context; validate it first,
  // like XMAInitializeContext (A3-R7-06). A getter on an
  // invalid context reads as 0.
  if (!context_ptr ||
      !GuestRangeReadable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return 0;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  return context.output_buffer_write_offset;
}

u32 XMAGetPacketMetadata_entry(mapped_void context_ptr) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The XMA_CONTEXT_DATA
  // ctor reads the whole 64-byte context; validate it first,
  // like XMAInitializeContext (A3-R7-06). A getter on an
  // invalid context reads as 0.
  if (!context_ptr ||
      !GuestRangeReadable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return 0;
  }
  XMA_CONTEXT_DATA context(context_ptr);
  return context.packet_metadata;
}

u32 XMAEnableContext_entry(mapped_void context_ptr) {
  StoreXmaContextIndexedRegister(REX_KERNEL_STATE(), 0x1940, context_ptr.guest_address());
  return 0;
}

u32 XMADisableContext_entry(mapped_void context_ptr, u32 wait) {
  X_HRESULT result = X_E_SUCCESS;
  StoreXmaContextIndexedRegister(REX_KERNEL_STATE(), 0x1A40, context_ptr.guest_address());
  if (!static_cast<audio::AudioSystem*>(REX_KERNEL_STATE()->emulator()->audio_system())
           ->xma_decoder()
           ->BlockOnContext(context_ptr.guest_address(), !wait)) {
    result = X_E_FALSE;
  }
  return result;
}

u32 XMABlockWhileInUse_entry(mapped_void context_ptr) {
  // (Hunt v1.4.6, ronda 8, A3-R8-07.) The loop below rebuilds
  // the 64-byte context on every iteration; validate it once
  // up front, like XMAInitializeContext (A3-R7-06).
  if (!context_ptr ||
      !GuestRangeReadable(context_ptr.guest_address(), sizeof(XMA_CONTEXT_DATA))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  do {
    XMA_CONTEXT_DATA context(context_ptr);
    if (!context.input_buffer_0_valid && !context.input_buffer_1_valid) {
      break;
    }
    if (!context.work_buffer_ptr) {
      break;
    }
    rex::thread::Sleep(std::chrono::milliseconds(1));
  } while (true);
  return 0;
}

}  // namespace rex::kernel::xboxkrnl

REX_EXPORT(__imp__XMACreateContext, rex::kernel::xboxkrnl::XMACreateContext_entry)
REX_EXPORT(__imp__XMAReleaseContext, rex::kernel::xboxkrnl::XMAReleaseContext_entry)
REX_EXPORT(__imp__XMAInitializeContext, rex::kernel::xboxkrnl::XMAInitializeContext_entry)
REX_EXPORT(__imp__XMASetLoopData, rex::kernel::xboxkrnl::XMASetLoopData_entry)
REX_EXPORT(__imp__XMAGetInputBufferReadOffset,
           rex::kernel::xboxkrnl::XMAGetInputBufferReadOffset_entry)
REX_EXPORT(__imp__XMASetInputBufferReadOffset,
           rex::kernel::xboxkrnl::XMASetInputBufferReadOffset_entry)
REX_EXPORT(__imp__XMASetInputBuffer0, rex::kernel::xboxkrnl::XMASetInputBuffer0_entry)
REX_EXPORT(__imp__XMAIsInputBuffer0Valid, rex::kernel::xboxkrnl::XMAIsInputBuffer0Valid_entry)
REX_EXPORT(__imp__XMASetInputBuffer0Valid, rex::kernel::xboxkrnl::XMASetInputBuffer0Valid_entry)
REX_EXPORT(__imp__XMASetInputBuffer1, rex::kernel::xboxkrnl::XMASetInputBuffer1_entry)
REX_EXPORT(__imp__XMAIsInputBuffer1Valid, rex::kernel::xboxkrnl::XMAIsInputBuffer1Valid_entry)
REX_EXPORT(__imp__XMASetInputBuffer1Valid, rex::kernel::xboxkrnl::XMASetInputBuffer1Valid_entry)
REX_EXPORT(__imp__XMAIsOutputBufferValid, rex::kernel::xboxkrnl::XMAIsOutputBufferValid_entry)
REX_EXPORT(__imp__XMASetOutputBufferValid, rex::kernel::xboxkrnl::XMASetOutputBufferValid_entry)
REX_EXPORT(__imp__XMAGetOutputBufferReadOffset,
           rex::kernel::xboxkrnl::XMAGetOutputBufferReadOffset_entry)
REX_EXPORT(__imp__XMASetOutputBufferReadOffset,
           rex::kernel::xboxkrnl::XMASetOutputBufferReadOffset_entry)
REX_EXPORT(__imp__XMAGetOutputBufferWriteOffset,
           rex::kernel::xboxkrnl::XMAGetOutputBufferWriteOffset_entry)
REX_EXPORT(__imp__XMAGetPacketMetadata, rex::kernel::xboxkrnl::XMAGetPacketMetadata_entry)
REX_EXPORT(__imp__XMAEnableContext, rex::kernel::xboxkrnl::XMAEnableContext_entry)
REX_EXPORT(__imp__XMADisableContext, rex::kernel::xboxkrnl::XMADisableContext_entry)
REX_EXPORT(__imp__XMABlockWhileInUse, rex::kernel::xboxkrnl::XMABlockWhileInUse_entry)
