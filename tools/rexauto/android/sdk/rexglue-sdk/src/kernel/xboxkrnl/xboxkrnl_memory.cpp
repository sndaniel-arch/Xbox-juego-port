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
#include <rex/kernel/xboxkrnl/private.h>
#include <rex/logging.h>
#include <rex/math.h>
#include <rex/hook.h>
#include <rex/types.h>
#include <rex/system/kernel_state.h>
#include <rex/system/xtypes.h>

namespace rex::kernel::xboxkrnl {
using namespace rex::system;

// (Hunt v1.4.6, ronda 7, A3-R7-05.) TranslateVirtual never validates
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


uint32_t ToXdkProtectFlags(uint32_t protect) {
  uint32_t result = 0;
  if (!(protect & memory::kMemoryProtectRead) && !(protect & memory::kMemoryProtectWrite)) {
    result = X_PAGE_NOACCESS;
  } else if ((protect & memory::kMemoryProtectRead) && !(protect & memory::kMemoryProtectWrite)) {
    result = X_PAGE_READONLY;
  } else {
    result = X_PAGE_READWRITE;
  }
  if (protect & memory::kMemoryProtectNoCache) {
    result |= X_PAGE_NOCACHE;
  }
  if (protect & memory::kMemoryProtectWriteCombine) {
    result |= X_PAGE_WRITECOMBINE;
  }
  return result;
}

uint32_t FromXdkProtectFlags(uint32_t protect) {
  uint32_t result = 0;
  if ((protect & X_PAGE_READONLY) | (protect & X_PAGE_EXECUTE_READ)) {
    result = memory::kMemoryProtectRead;
  } else if ((protect & X_PAGE_READWRITE) | (protect & X_PAGE_EXECUTE_READWRITE)) {
    result = memory::kMemoryProtectRead | memory::kMemoryProtectWrite;
  }
  if (protect & X_PAGE_NOCACHE) {
    result |= memory::kMemoryProtectNoCache;
  }
  if (protect & X_PAGE_WRITECOMBINE) {
    result |= memory::kMemoryProtectWriteCombine;
  }
  return result;
}

u32 NtAllocateVirtualMemory_entry(mapped_u32 base_addr_ptr, mapped_u32 region_size_ptr,
                                  u32 alloc_type, u32 protect_bits, u32 debug_memory) {
  uint32_t input_base = base_addr_ptr ? static_cast<uint32_t>(*base_addr_ptr) : 0;
  uint32_t input_size = region_size_ptr ? static_cast<uint32_t>(*region_size_ptr) : 0;
  REXKRNL_IMPORT_TRACE(
      "NtAllocateVirtualMemory", "base={:#x} size={:#x} type={:#x} protect={:#x} debug={}",
      input_base, input_size, (uint32_t)alloc_type, (uint32_t)protect_bits, (uint32_t)debug_memory);

  // NTSTATUS
  // _Inout_  PVOID *BaseAddress,
  // _Inout_  PSIZE_T RegionSize,
  // _In_     ULONG AllocationType,
  // _In_     ULONG Protect
  // _In_     BOOLEAN DebugMemory

  // (Hunt v1.4.6, ronda 7, A3-R7-05.) Both pointers are IN/OUT 4-byte
  // values, read below and written back at the end: validate their
  // ranges before the first dereference. (A NULL one still reports
  // INVALID_PARAMETER through the check below, as before.)
  if ((base_addr_ptr &&
       !GuestRangeWritable(base_addr_ptr.guest_address(), sizeof(uint32_t))) ||
      (region_size_ptr &&
       !GuestRangeWritable(region_size_ptr.guest_address(), sizeof(uint32_t)))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  assert_not_null(base_addr_ptr);
  assert_not_null(region_size_ptr);

  // Set to TRUE when allocation is from devkit memory area.
  // assert_true(debug_memory == 0);
  // just warn tf am i gunna do about it
  if ((uint32_t)debug_memory != 0)
    REXKRNL_WARN("attmpted allocation to devkit memory area (debug_memory={})",
                 (uint32_t)debug_memory);

  // This allocates memory from the kernel heap, which is initialized on startup
  // and shared by both the kernel implementation and user code.
  // The xe_memory_ref object is used to actually get the memory, and although
  // it's simple today we could extend it to do better things in the future.

  // Must request a size.
  if (!base_addr_ptr || !region_size_ptr || !*region_size_ptr) {
    return X_STATUS_INVALID_PARAMETER;
  }
  // Check allocation type.
  if (!(alloc_type & (X_MEM_COMMIT | X_MEM_RESET | X_MEM_RESERVE))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  // If MEM_RESET is set only MEM_RESET can be set.
  if (alloc_type & X_MEM_RESET && (alloc_type & ~X_MEM_RESET)) {
    return X_STATUS_INVALID_PARAMETER;
  }
  // Don't allow games to set execute bits.
  if (protect_bits & (X_PAGE_EXECUTE | X_PAGE_EXECUTE_READ | X_PAGE_EXECUTE_READWRITE |
                      X_PAGE_EXECUTE_WRITECOPY)) {
    REXKRNL_WARN("Game setting EXECUTE bit on allocation");
  }

  uint32_t page_size;
  if (*base_addr_ptr != 0) {
    // ignore specified page size when base address is specified.
    auto heap = REX_KERNEL_MEMORY()->LookupHeap(*base_addr_ptr);
    if (!heap || heap->heap_type() != memory::HeapType::kGuestVirtual) {
      return X_STATUS_INVALID_PARAMETER;
    }
    page_size = heap->page_size();
  } else {
    // Adjust size.
    page_size = 4 * 1024;
    if (alloc_type & X_MEM_LARGE_PAGES) {
      page_size = 64 * 1024;
    }
  }

  // Round the base address down to the nearest page boundary.
  uint32_t adjusted_base = *base_addr_ptr - (*base_addr_ptr % page_size);
  // For some reason, some games pass in negative sizes.
  // (Hunt v1.4.6, ronda 10, A3-R10-14.) Negating INT_MIN (region_size
  // == 0x80000000) was UB; in practice it wrapped to INT_MIN and the
  // allocation failed with NO_MEMORY, so this is behaviour-preserving:
  // take the magnitude in unsigned arithmetic instead.
  uint32_t adjusted_size =
      int32_t(*region_size_ptr) < 0
          ? static_cast<uint32_t>(0) - region_size_ptr.value()
          : region_size_ptr.value();
  // Use 64KB allocation granularity when no base address is specified,
  // matching Xbox 360 behavior. With a base address, use the heap's page size.
  adjusted_size = rex::round_up(adjusted_size, adjusted_base ? page_size : 64 * 1024);

  // Allocate.
  uint32_t allocation_type = 0;
  if (alloc_type & X_MEM_RESERVE) {
    allocation_type |= memory::kMemoryAllocationReserve;
  }
  if (alloc_type & X_MEM_COMMIT) {
    allocation_type |= memory::kMemoryAllocationCommit;
  }
  if (alloc_type & X_MEM_RESET) {
    REXKRNL_ERROR("X_MEM_RESET not implemented");
    assert_always();
  }
  uint32_t protect = FromXdkProtectFlags(protect_bits);
  uint32_t address = 0;
  memory::BaseHeap* heap;
  memory::HeapAllocationInfo prev_alloc_info = {};
  bool was_commited = false;

  if (adjusted_base != 0) {
    heap = REX_KERNEL_MEMORY()->LookupHeap(adjusted_base);
    if (!heap) {
      return X_STATUS_INVALID_PARAMETER;
    }
    if (heap->page_size() != page_size) {
      // Specified the wrong page size for the wrong heap.
      return X_STATUS_ACCESS_DENIED;
    }
    was_commited = heap->QueryRegionInfo(adjusted_base, &prev_alloc_info) &&
                   (prev_alloc_info.state & memory::kMemoryAllocationCommit) != 0;

    if (heap->AllocFixed(adjusted_base, adjusted_size, page_size, allocation_type, protect)) {
      address = adjusted_base;
    }
  } else {
    bool top_down = !!(alloc_type & X_MEM_TOP_DOWN);
    heap = REX_KERNEL_MEMORY()->LookupHeapByType(false, page_size);
    heap->Alloc(adjusted_size, page_size, allocation_type, protect, top_down, &address);
  }
  if (!address) {
    // Failed - assume no memory available.
    return X_STATUS_NO_MEMORY;
  }

  // Zero memory, if needed.
  if (address && !(alloc_type & X_MEM_NOZERO)) {
    if (alloc_type & X_MEM_COMMIT) {
      if (!(protect & memory::kMemoryProtectWrite)) {
        heap->Protect(address, adjusted_size,
                      memory::kMemoryProtectRead | memory::kMemoryProtectWrite);
      }
      if (!was_commited) {
        REX_KERNEL_MEMORY()->Zero(address, adjusted_size);
      }
      if (!(protect & memory::kMemoryProtectWrite)) {
        heap->Protect(address, adjusted_size, protect);
      }
    }
  }
  // Stash back.
  // Maybe set X_STATUS_ALREADY_COMMITTED if MEM_COMMIT?
  *base_addr_ptr = address;
  *region_size_ptr = adjusted_size;
  REXKRNL_IMPORT_RESULT("NtAllocateVirtualMemory", "0x0 addr={:#x} size={:#x}", address,
                        adjusted_size);
  return X_STATUS_SUCCESS;
}

u32 NtProtectVirtualMemory_entry(mapped_u32 base_addr_ptr, mapped_u32 region_size_ptr,
                                 u32 protect_bits, mapped_u32 old_protect, u32 debug_memory) {
  // (Hunt v1.4.6, ronda 7, A3-R7-05.) base_addr_ptr/region_size_ptr
  // are read and written back (4 bytes each); old_protect is written
  // when non-NULL. Validate all three ranges before the first read.
  if ((base_addr_ptr &&
       !GuestRangeWritable(base_addr_ptr.guest_address(), sizeof(uint32_t))) ||
      (region_size_ptr &&
       !GuestRangeWritable(region_size_ptr.guest_address(), sizeof(uint32_t))) ||
      (old_protect &&
       !GuestRangeWritable(old_protect.guest_address(), sizeof(uint32_t)))) {
    return X_STATUS_INVALID_PARAMETER;
  }
  // Set to TRUE when this memory refers to devkit memory area.
  assert_true(debug_memory == 0);

  // Must request a size.
  if (!base_addr_ptr || !region_size_ptr || !*region_size_ptr) {
    return X_STATUS_INVALID_PARAMETER;
  }

  // Don't allow games to set execute bits.
  if (protect_bits & (X_PAGE_EXECUTE | X_PAGE_EXECUTE_READ | X_PAGE_EXECUTE_READWRITE |
                      X_PAGE_EXECUTE_WRITECOPY)) {
    REXKRNL_WARN("Game setting EXECUTE bit on protect");
    return X_STATUS_INVALID_PAGE_PROTECTION;
  }

  auto heap = REX_KERNEL_MEMORY()->LookupHeap(*base_addr_ptr);
// (Hunt v1.4.6, ronda 10, A3-R10-01.) LookupHeap returns nullptr for 0x7F000000-0x80000000 and
  // >= 0xFFD00000: the heap_type() deref below used to be a host null
  // deref for a guest address in either gap (the :202 sibling checks).
  if (!heap || heap->heap_type() != memory::HeapType::kGuestVirtual) {
    return X_STATUS_INVALID_PARAMETER;
  }
  // Adjust the base downwards to the nearest page boundary.
  uint32_t adjusted_base = *base_addr_ptr - (*base_addr_ptr % heap->page_size());
  uint32_t adjusted_size = rex::round_up(*region_size_ptr, heap->page_size());
  uint32_t protect = FromXdkProtectFlags(protect_bits);

  uint32_t tmp_old_protect = 0;

  // FIXME: I think it's valid for NtProtectVirtualMemory to span regions, but
  // as of now our implementation will fail in this case. Need to verify.
  if (!heap->Protect(adjusted_base, adjusted_size, protect, &tmp_old_protect)) {
    return X_STATUS_ACCESS_DENIED;
  }

  // Write back output variables.
  *base_addr_ptr = adjusted_base;
  *region_size_ptr = adjusted_size;

  if (old_protect) {
    *old_protect = tmp_old_protect;
  }

  return X_STATUS_SUCCESS;
}

u32 NtFreeVirtualMemory_entry(mapped_u32 base_addr_ptr, mapped_u32 region_size_ptr, u32 free_type,
                              u32 debug_memory) {
  // (Audit A3, ronda 6, R6-06.) Both pointers are IN/OUT and are read
  // on entry; a NULL one used to read/write guest address 0.
  if (!base_addr_ptr || !region_size_ptr) {
    return X_STATUS_INVALID_PARAMETER;
  }

  // (Hunt v1.4.6, ronda 7, A3-R7-05.) Same pointers, same class: the
  // NULL-check above does not prove the 4-byte ranges are mapped.
  if (!GuestRangeWritable(base_addr_ptr.guest_address(), sizeof(uint32_t)) ||
      !GuestRangeWritable(region_size_ptr.guest_address(), sizeof(uint32_t))) {
    return X_STATUS_INVALID_PARAMETER;
  }

  uint32_t base_addr_value = *base_addr_ptr;
  uint32_t region_size_value = *region_size_ptr;
  REXKRNL_IMPORT_TRACE("NtFreeVirtualMemory", "base={:#x} size={:#x} type={:#x} debug={}",
                       base_addr_value, region_size_value, (uint32_t)free_type,
                       (uint32_t)debug_memory);
  // X_MEM_DECOMMIT | X_MEM_RELEASE

  // NTSTATUS
  // _Inout_  PVOID *BaseAddress,
  // _Inout_  PSIZE_T RegionSize,
  // _In_     ULONG FreeType
  // _In_     BOOLEAN DebugMemory

  // Set to TRUE when freeing external devkit memory.
  assert_true(debug_memory == 0);

  if (!base_addr_value) {
    return X_STATUS_MEMORY_NOT_ALLOCATED;
  }

  auto heap = REX_KERNEL_MEMORY()->LookupHeap(base_addr_value);
// (Hunt v1.4.6, ronda 10, A3-R10-01.) See NtProtectVirtualMemory above: null heap is a guest
  // address in a heap-map gap, not a virtual allocation.
  if (!heap || heap->heap_type() != memory::HeapType::kGuestVirtual) {
    return X_STATUS_INVALID_PARAMETER;
  }
  bool result = false;
  if (free_type == X_MEM_DECOMMIT) {
    // If zero, we may need to query size (free whole region).
    assert_not_zero(region_size_value);

    region_size_value = rex::round_up(region_size_value, heap->page_size());
    result = heap->Decommit(base_addr_value, region_size_value);
  } else {
    result = heap->Release(base_addr_value, &region_size_value);
  }
  if (!result) {
    return X_STATUS_UNSUCCESSFUL;
  }

  *base_addr_ptr = base_addr_value;
  *region_size_ptr = region_size_value;
  REXKRNL_IMPORT_RESULT("NtFreeVirtualMemory", "0x0");
  return X_STATUS_SUCCESS;
}

struct X_MEMORY_BASIC_INFORMATION {
  be<uint32_t> base_address;
  be<uint32_t> allocation_base;
  be<uint32_t> allocation_protect;
  be<uint32_t> region_size;
  be<uint32_t> state;
  be<uint32_t> protect;
  be<uint32_t> type;
};

u32 NtQueryVirtualMemory_entry(u32 base_address,
                               ppc_ptr_t<X_MEMORY_BASIC_INFORMATION> memory_basic_information_ptr,
                               u32 region_type) {
  switch ((uint32_t)region_type) {
    case 0:
    case 1:
    case 2:
      break;
    default:
      return X_STATUS_INVALID_PARAMETER;
  }

  // (Hunt v1.4.6, ronda 7, A3-R7-05.) The output struct used to be
  // written with not even a NULL-check (~28 bytes at guest address 0
  // or past the end of the mapping).
  if (!memory_basic_information_ptr ||
      !GuestRangeWritable(memory_basic_information_ptr.guest_address(),
                          sizeof(X_MEMORY_BASIC_INFORMATION))) {
    return X_STATUS_INVALID_PARAMETER;
  }

  auto heap = REX_KERNEL_MEMORY()->LookupHeap(base_address);
  memory::HeapAllocationInfo alloc_info;
  if (heap == nullptr || !heap->QueryRegionInfo(base_address, &alloc_info)) {
    return X_STATUS_INVALID_PARAMETER;
  }

  memory_basic_information_ptr->base_address = alloc_info.base_address;
  memory_basic_information_ptr->allocation_base = alloc_info.allocation_base;
  memory_basic_information_ptr->allocation_protect =
      ToXdkProtectFlags(alloc_info.allocation_protect);
  memory_basic_information_ptr->region_size = alloc_info.region_size;
  // https://docs.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-memory_basic_information
  // State: ... This member can be one of the following values: MEM_COMMIT,
  // MEM_FREE, MEM_RESERVE.
  // State queried by Beautiful Katamari before displaying the loading screen.
  uint32_t x_state;
  if (alloc_info.state & memory::kMemoryAllocationCommit) {
    assert_not_zero(alloc_info.state & memory::kMemoryAllocationReserve);
    x_state = X_MEM_COMMIT;
  } else if (alloc_info.state & memory::kMemoryAllocationReserve) {
    x_state = X_MEM_RESERVE;
  } else {
    x_state = X_MEM_FREE;
  }
  memory_basic_information_ptr->state = x_state;
  memory_basic_information_ptr->protect = ToXdkProtectFlags(alloc_info.protect);
  memory_basic_information_ptr->type = X_MEM_PRIVATE;

  return X_STATUS_SUCCESS;
}

u32 MmAllocatePhysicalMemoryEx_entry(u32 flags, u32 region_size, u32 protect_bits,
                                     u32 min_addr_range, u32 max_addr_range, u32 alignment) {
  REXKRNL_IMPORT_TRACE("MmAllocatePhysicalMemoryEx",
                       "flags={:#x} size={:#x} protect={:#x} min={:#x} max={:#x} align={:#x}",
                       (uint32_t)flags, (uint32_t)region_size, (uint32_t)protect_bits,
                       (uint32_t)min_addr_range, (uint32_t)max_addr_range, (uint32_t)alignment);

  // Check protection bits.
  if (!(protect_bits & (X_PAGE_READONLY | X_PAGE_READWRITE))) {
    REXKRNL_ERROR("MmAllocatePhysicalMemoryEx: bad protection bits");
    return 0;
  }

  // Either may be OR'ed into protect_bits:
  // X_PAGE_NOCACHE
  // X_PAGE_WRITECOMBINE
  // We could use this to detect what's likely GPU-synchronized memory
  // and let the GPU know we're messing with it (or even allocate from
  // the GPU). At least the D3D command buffer is X_PAGE_WRITECOMBINE.

  // Calculate page size.
  // Default            = 4KB
  // X_MEM_LARGE_PAGES  = 64KB
  // X_MEM_16MB_PAGES   = 16MB
  uint32_t page_size = 4 * 1024;
  if (protect_bits & X_MEM_LARGE_PAGES) {
    page_size = 64 * 1024;
  } else if (protect_bits & X_MEM_16MB_PAGES) {
    page_size = 16 * 1024 * 1024;
  }

  // Round up the region size and alignment to the next page.
  uint32_t adjusted_size = rex::round_up(region_size, page_size);
  uint32_t adjusted_alignment = rex::round_up(alignment, page_size);

  uint32_t allocation_type = memory::kMemoryAllocationReserve | memory::kMemoryAllocationCommit;
  uint32_t protect = FromXdkProtectFlags(protect_bits);
  bool top_down = true;
  auto heap =
      static_cast<memory::PhysicalHeap*>(REX_KERNEL_MEMORY()->LookupHeapByType(true, page_size));
  // min_addr_range/max_addr_range are bounds in physical memory, not virtual.
  uint32_t heap_base = heap->heap_base();
  uint32_t heap_physical_address_offset = heap->GetPhysicalAddress(heap_base);
  // NOTE: xenia-canary has a per-title workaround (ignore_offset_for_ranged_allocations cvar)
  // for title 545108B4 where min_addr_range comparison fails due to 0x1000 offset.
  // If needed, set heap_physical_address_offset = 0 when min_addr_range && max_addr_range.
  // Reference: xenia-canary 81aaf98e0.
  uint32_t heap_min_addr = rex::sat_sub(min_addr_range, heap_physical_address_offset);
  uint32_t heap_max_addr = rex::sat_sub(max_addr_range, heap_physical_address_offset);
  uint32_t heap_size = heap->heap_size();
  heap_min_addr = heap_base + std::min(heap_min_addr, heap_size - 1);
  heap_max_addr = heap_base + std::min(heap_max_addr, heap_size - 1);
  uint32_t base_address;
  if (!heap->AllocRange(heap_min_addr, heap_max_addr, adjusted_size, adjusted_alignment,
                        allocation_type, protect, top_down, &base_address)) {
    // Failed - assume no memory available.
    return 0;
  }
  REXKRNL_IMPORT_RESULT("MmAllocatePhysicalMemoryEx", "addr={:#x}", base_address);

  return base_address;
}

u32 MmAllocatePhysicalMemory_entry(u32 flags, u32 region_size, u32 protect_bits) {
  return MmAllocatePhysicalMemoryEx_entry(flags, region_size, protect_bits, 0, 0xFFFFFFFFu, 0);
}

void MmFreePhysicalMemory_entry(u32 type, u32 base_address) {
  REXKRNL_IMPORT_TRACE("MmFreePhysicalMemory", "type={:#x} addr={:#x}", (uint32_t)type,
                       (uint32_t)base_address);

  assert_true((base_address & 0x1F) == 0);

  auto heap = REX_KERNEL_MEMORY()->LookupHeap(base_address);
// (Hunt v1.4.6, ronda 10, A3-R10-01.) This entry had no guard at all -- not even a heap-type
  // check -- so a guest address in a heap-map gap null-derefed on
  // Release(). Nothing owns such an address, so there is nothing to
  // free (same no-op SystemHeapFree already does for gap addresses).
  if (!heap) {
    return;
  }
  heap->Release(base_address);
}

u32 MmQueryAddressProtect_entry(u32 base_address) {
  auto heap = REX_KERNEL_MEMORY()->LookupHeap(base_address);
// (Hunt v1.4.6, ronda 10, A3-R10-01.) See NtProtectVirtualMemory above.
  if (!heap) {
    return 0;
  }
  uint32_t access;
  if (!heap->QueryProtect(base_address, &access)) {
    access = 0;
  }
  access = !access ? 0 : ToXdkProtectFlags(access);

  return access;
}

void MmSetAddressProtect_entry(mapped_void base_address, u32 region_size, u32 protect_bits) {
  constexpr uint32_t required_protect_bits = X_PAGE_NOACCESS | X_PAGE_READONLY | X_PAGE_READWRITE |
                                             X_PAGE_EXECUTE_READ | X_PAGE_EXECUTE_READWRITE;

  if (rex::bit_count(uint32_t(protect_bits) & required_protect_bits) != 1) {
    assert_false(rex::bit_count(uint32_t(protect_bits) & required_protect_bits) > 1);
    return;
  }

  uint32_t protect = FromXdkProtectFlags(protect_bits);
  auto heap = REX_KERNEL_MEMORY()->LookupHeap(base_address.guest_address());
  if (!heap) {
    return;
  }
  if (heap->heap_type() == memory::HeapType::kGuestXex) {
    return;
  }

  heap->Protect(base_address.guest_address(), region_size, protect);
}

u32 MmQueryAllocationSize_entry(mapped_void base_address) {
  auto heap = REX_KERNEL_MEMORY()->LookupHeap(base_address.guest_address());
// (Hunt v1.4.6, ronda 10, A3-R10-01.) See NtProtectVirtualMemory above.
  if (!heap) {
    return 0;
  }
  uint32_t size;
  if (!heap->QuerySize(base_address.guest_address(), &size)) {
    size = 0;
  }

  return size;
}

// (Hunt v1.4.6, ronda 10, A3-R10-04.) A guest address is only a
// freeable system-heap allocation if it is the start of a live
// (committed) region: BaseHeap::Release already rejects a
// non-region-start, but it happily frees ANY region start, including
// a live game allocation the guest merely guessed. QueryRegionInfo
// reports allocation_base == the region start and state == 0 for a
// free region, so both checks together reject interior pages, free
// regions and gap addresses. This cannot prove ownership -- no live
// allocation tracking exists -- so freeing another live region start
// remains possible; see NOTES.md.
static bool GuestSystemHeapRegionStart(uint32_t guest_address) {
  auto* heap = REX_KERNEL_MEMORY()->LookupHeap(guest_address);
  if (!heap) {
    return false;
  }
  rex::memory::HeapAllocationInfo info;
  if (!heap->QueryRegionInfo(guest_address, &info)) {
    return false;
  }
  return info.state != 0 && info.allocation_base == guest_address;
}

// https://code.google.com/p/vdash/source/browse/trunk/vdash/include/kernel.h
struct X_MM_QUERY_STATISTICS_SECTION {
  rex::be<uint32_t> available_pages;
  rex::be<uint32_t> total_virtual_memory_bytes;
  rex::be<uint32_t> reserved_virtual_memory_bytes;
  rex::be<uint32_t> physical_pages;
  rex::be<uint32_t> pool_pages;
  rex::be<uint32_t> stack_pages;
  rex::be<uint32_t> image_pages;
  rex::be<uint32_t> heap_pages;
  rex::be<uint32_t> virtual_pages;
  rex::be<uint32_t> page_table_pages;
  rex::be<uint32_t> cache_pages;
};

struct X_MM_QUERY_STATISTICS_RESULT {
  rex::be<uint32_t> size;
  rex::be<uint32_t> total_physical_pages;
  rex::be<uint32_t> kernel_pages;
  X_MM_QUERY_STATISTICS_SECTION title;
  X_MM_QUERY_STATISTICS_SECTION system;
  rex::be<uint32_t> highest_physical_page;
};
static_assert_size(X_MM_QUERY_STATISTICS_RESULT, 104);

u32 MmQueryStatistics_entry(ppc_ptr_t<X_MM_QUERY_STATISTICS_RESULT> stats_ptr) {
  if (!stats_ptr) {
    return X_STATUS_INVALID_PARAMETER;
  }

  // (Hunt v1.4.6, ronda 7, A3-R7-05.) stats_ptr->size is read and the
  // whole 104-byte struct is then zeroed and filled: validate the
  // range before the first field read.
  if (!GuestRangeWritable(stats_ptr.guest_address(),
                          sizeof(X_MM_QUERY_STATISTICS_RESULT))) {
    return X_STATUS_INVALID_PARAMETER;
  }

  const uint32_t size = sizeof(X_MM_QUERY_STATISTICS_RESULT);

  if (stats_ptr->size != size) {
    return X_STATUS_BUFFER_TOO_SMALL;
  }

  // Zero out the struct.
  stats_ptr.Zero();

  // Set the constants the game is likely asking for.
  // These numbers are mostly guessed. If the game is just checking for
  // memory, this should satisfy it. If it's actually verifying things
  // this won't work :/
  stats_ptr->size = size;

  stats_ptr->total_physical_pages = 0x00020000;  // 512mb / 4kb pages
  stats_ptr->kernel_pages = 0x00000100;

  uint32_t reserved_pages = 0;
  uint32_t unreserved_pages = 0;
  uint32_t used_pages = 0;
  uint32_t reserved_pages_bytes = 0;
  const memory::BaseHeap* physical_heaps[3] = {
      REX_KERNEL_MEMORY()->LookupHeapByType(true, 0x1000),
      REX_KERNEL_MEMORY()->LookupHeapByType(true, 0x10000),
      REX_KERNEL_MEMORY()->LookupHeapByType(true, 0x1000000)};

  REX_KERNEL_MEMORY()->GetHeapsPageStatsSummary(physical_heaps, std::size(physical_heaps),
                                                unreserved_pages, reserved_pages, used_pages,
                                                reserved_pages_bytes);

  assert_true(used_pages < stats_ptr->total_physical_pages);

  stats_ptr->title.available_pages =
      stats_ptr->total_physical_pages - stats_ptr->kernel_pages - used_pages;
  stats_ptr->title.total_virtual_memory_bytes = 0x2FFE0000;
  stats_ptr->title.reserved_virtual_memory_bytes = reserved_pages_bytes;
  stats_ptr->title.physical_pages = 0x00001000;  // TODO(gibbed): FIXME
  stats_ptr->title.pool_pages = 0x00000010;
  stats_ptr->title.stack_pages = 0x00000100;
  stats_ptr->title.image_pages = 0x00000100;
  stats_ptr->title.heap_pages = 0x00000100;
  stats_ptr->title.virtual_pages = 0x00000100;
  stats_ptr->title.page_table_pages = 0x00000100;
  stats_ptr->title.cache_pages = 0x00000100;

  stats_ptr->system.available_pages = 0x00000000;
  stats_ptr->system.total_virtual_memory_bytes = 0x00000000;
  stats_ptr->system.reserved_virtual_memory_bytes = 0x00000000;
  stats_ptr->system.physical_pages = 0x00000000;
  stats_ptr->system.pool_pages = 0x00000000;
  stats_ptr->system.stack_pages = 0x00000000;
  stats_ptr->system.image_pages = 0x00000000;
  stats_ptr->system.heap_pages = 0x00000000;
  stats_ptr->system.virtual_pages = 0x00000000;
  stats_ptr->system.page_table_pages = 0x00000000;
  stats_ptr->system.cache_pages = 0x00000000;

  stats_ptr->highest_physical_page = 0x0001FFFF;

  return X_STATUS_SUCCESS;
}

// https://msdn.microsoft.com/en-us/library/windows/hardware/ff554547(v=vs.85).aspx
u32 MmGetPhysicalAddress_entry(u32 base_address) {
  // base_address = result of MmAllocatePhysicalMemory.
  uint32_t physical_address = REX_KERNEL_MEMORY()->GetPhysicalAddress(base_address);
  assert_true(physical_address != UINT32_MAX);
  if (physical_address == UINT32_MAX) {
    physical_address = 0;
  }
  REXKRNL_IMPORT_RESULT("MmGetPhysicalAddress", "addr={:#x} -> {:#x}", (uint32_t)base_address,
                        physical_address);
  return physical_address;
}

u32 MmMapIoSpace_entry(u32 unk0, mapped_void src_address, u32 size, u32 flags) {
  // I've only seen this used to map XMA audio contexts.
  // The code seems fine with taking the src address, so this just returns that.
  // If others start using it there could be problems.
  assert_true(unk0 == 2);
  assert_true(size == 0x40);
  assert_true(flags == 0x404);

  return src_address.guest_address();
}

struct X_POOL_ALLOC_HEADER {
  uint8_t unk_0;
  uint8_t unk_1;
  uint8_t unk_2;
  uint8_t unk_3;
  rex::be<uint32_t> tag;
};
static_assert_size(X_POOL_ALLOC_HEADER, 8);

u32 ExAllocatePoolTypeWithTag_entry(u32 size, u32 tag, u32 zero) {
  if (size <= 0xFD8) {
    uint32_t adjusted_size = size + sizeof(X_POOL_ALLOC_HEADER);
    uint32_t addr = REX_KERNEL_MEMORY()->SystemHeapAlloc(adjusted_size, 64);
    if (!addr)
      return 0;
    auto header = REX_KERNEL_MEMORY()->TranslateVirtual<X_POOL_ALLOC_HEADER*>(addr);
    header->unk_2 = 170;  // magic marker
    header->tag = (uint32_t)tag;
    return addr + sizeof(X_POOL_ALLOC_HEADER);
  } else {
    return REX_KERNEL_MEMORY()->SystemHeapAlloc(size, 4096);
  }
}

u32 ExAllocatePool_entry(u32 size) {
  const uint32_t none = 0x656E6F4E;  // 'None'
  return ExAllocatePoolTypeWithTag_entry(size, none, 0);
}

void ExFreePool_entry(mapped_void base_address) {
  uint32_t addr = base_address.guest_address();
  if ((addr & (4096 - 1)) == 0) {
    // Page-aligned: large allocation with no pool header.
    // (Hunt v1.4.6, ronda 10, A3-R10-04.) The old code freed ANY
    // page-aligned address in the system heap. Only a live region
    // start may be freed; anything else is silently ignored, like
    // SystemHeapFree already does for a gap address.
    if (!GuestSystemHeapRegionStart(addr)) {
      return;
    }
    REX_KERNEL_MEMORY()->SystemHeapFree(addr);
  } else {
    // Small allocation: subtract pool header to get real alloc base.
    // (Hunt v1.4.6, ronda 10, A3-R10-04.) The allocation wrote the
    // unk_2 == 170 magic into the header at alloc time and the free
    // never checked it, so any address 8 bytes past a region start
    // freed that region. Require the header to be readable, carry
    // the magic, and sit at a live region start.
    if (addr < sizeof(X_POOL_ALLOC_HEADER)) {
      return;
    }
    uint32_t header_addr = addr - sizeof(X_POOL_ALLOC_HEADER);
    if (!GuestRangeReadable(header_addr, sizeof(X_POOL_ALLOC_HEADER))) {
      return;
    }
    auto header = REX_KERNEL_MEMORY()->TranslateVirtual<const X_POOL_ALLOC_HEADER*>(header_addr);
    if (header->unk_2 != 170 || !GuestSystemHeapRegionStart(header_addr)) {
      return;
    }
    REX_KERNEL_MEMORY()->SystemHeapFree(header_addr);
  }
}

u32 KeGetImagePageTableEntry_entry(mapped_void address) {
  auto heap = REX_KERNEL_MEMORY()->LookupHeap(address.guest_address());
  if (!heap || heap->heap_type() != memory::HeapType::kGuestXex) {
    return 0;
  }
  uint32_t result = address.guest_address() - heap->heap_base();
  result /= heap->page_size();
  if (heap->page_size() < 65536) {
    result |= 0x40000000;
  }
  return result & 0x400FFFFF;
}

u32 KeLockL2_entry() {
  // TODO
  return 0;
}

void KeUnlockL2_entry() {}

u32 MmCreateKernelStack_entry(u32 stack_size, u32 r4) {
  assert_zero(r4);  // Unknown argument.

  auto stack_size_aligned = (stack_size + 0xFFF) & 0xFFFFF000;
  uint32_t stack_alignment = (stack_size & 0xF000) ? 0x1000 : 0x10000;

  uint32_t stack_address = 0;
  auto* heap = REX_KERNEL_STATE()->memory()->LookupHeap(0x70000000);
  // (Hunt v1.4.6, ronda 10, A3-R10-14.) AllocRange sets *out_address
  // = 0 on entry and its return was ignored, so a failed allocation
  // returned 0 + stack_size -- a bogus stack top reported as success
  // and then used as a real kernel stack. Fail honestly instead.
  // (The heap itself is the fixed 0x70000000 stack heap; a null heap
  // here is the same failure.)
  if (!heap ||
      !heap->AllocRange(0x70000000, 0x7F000000, stack_size_aligned, stack_alignment,
                        memory::kMemoryAllocationReserve | memory::kMemoryAllocationCommit,
                        memory::kMemoryProtectRead | memory::kMemoryProtectWrite, false,
                        &stack_address) ||
      !stack_address) {
    return 0;
  }
  return stack_address + stack_size;
}

u32 MmDeleteKernelStack_entry(mapped_void stack_base, mapped_void stack_end) {
  // Release the stack (where stack_end is the low address)
  if (REX_KERNEL_STATE()->memory()->LookupHeap(0x70000000)->Release(stack_end.guest_address())) {
    return X_STATUS_SUCCESS;
  }

  return X_STATUS_UNSUCCESSFUL;
}

u32 ExAllocatePoolWithTag_entry(u32 numbytes, u32 tag, u32 zero) {
  return ExAllocatePoolTypeWithTag_entry(numbytes, tag, zero);
}

u32 MmIsAddressValid_entry(u32 address) {
  auto heap = REX_KERNEL_MEMORY()->LookupHeap(address);
  if (!heap) {
    return 0;
  }
  return heap->QueryRangeAccess(address, address) != rex::memory::PageAccess::kNoAccess;
}

u32 NtAllocateEncryptedMemory_entry(u32 unk, u32 region_size, mapped_u32 base_addr_ptr) {
  // (Audit A3, ronda 6, R6-06.) A NULL base_addr_ptr used to write the
  // allocated address to guest address 0. Same check shape as
  // NtFreeEncryptedMemory just below, which already guards its pointer.
  if (!base_addr_ptr) {
    return X_STATUS_INVALID_PARAMETER;
  }

  // (Hunt v1.4.6, ronda 10, A3-R10-08.) The heap IS checked below
  // (:853), but *base_addr_ptr is written with only the NULL check
  // above: validate the 4-byte out-param range first.
  if (!GuestRangeWritable(base_addr_ptr.guest_address(), sizeof(uint32_t))) {
    return X_STATUS_INVALID_PARAMETER;
  }

  if (!region_size) {
    return X_STATUS_INVALID_PARAMETER;
  }

  const uint32_t region_size_adjusted = rex::round_up(uint32_t(region_size), 64 * 1024);
  if (region_size_adjusted > 16 * 1024 * 1024) {
    return X_STATUS_INVALID_PARAMETER;
  }

  uint32_t out_address = 0;
  auto heap = REX_KERNEL_MEMORY()->LookupHeap(0x8C000000);
  if (!heap) {
    return X_STATUS_UNSUCCESSFUL;
  }
  if (!heap->AllocRange(
          0x8C000000, 0x8FFFFFFF, region_size_adjusted, 64 * 1024, memory::kMemoryAllocationCommit,
          memory::kMemoryProtectRead | memory::kMemoryProtectWrite, false, &out_address)) {
    return X_STATUS_UNSUCCESSFUL;
  }

  REXKRNL_IMPORT_RESULT("NtAllocateEncryptedMemory", "addr={:#x}", out_address);
  *base_addr_ptr = out_address;
  return X_STATUS_SUCCESS;
}

u32 NtFreeEncryptedMemory_entry(u32 region_type, mapped_u32 base_address_ptr) {
  if (!base_address_ptr) {
    return X_STATUS_INVALID_PARAMETER;
  }

  // (Hunt v1.4.6, ronda 10, A3-R10-08.) *base_address_ptr is read
  // below with only the NULL check above: validate the 4-byte range
  // first (same class as NtAllocateEncryptedMemory just above).
  if (!GuestRangeReadable(base_address_ptr.guest_address(), sizeof(uint32_t))) {
    return X_STATUS_INVALID_PARAMETER;
  }

  auto heap = REX_KERNEL_MEMORY()->LookupHeap(0x80000000);
  if (!heap) {
    return X_STATUS_INVALID_PARAMETER;
  }
  // (Hunt v1.4.6, ronda 32, A3-R32-04.) *base_address_ptr is a
  // guest-controlled page index and heap->page_size() is 64 KiB, so
  // the old u32 product wrapped past 4 GiB: index 0x1000 already
  // lands at 0x90000000 -- the other kGuestXex heap -- and passes
  // the heap-type check below, so SystemHeapFree freed whatever
  // live XEX region starts there; index 0x10000 wraps back to
  // 0x80000000 and frees an encrypted page that is not the caller's.
  // NtAllocateEncryptedMemory only ever hands out 0x8C000000 -
  // 0x8FFFFFFF (its AllocRange bounds just above), so compute in
  // 64 bits and reject anything outside that range. (With 0 live
  // sites in this title the input domain is the alloc range, not
  // observed calls; if the argument were ever an address instead
  // of an index, no bound could fix the free -- but freeing outside
  // the allocated range is wrong under either reading.)
  const uint64_t encrypt_address64 = uint64_t(heap->heap_base()) +
                                     uint64_t(heap->page_size()) * (*base_address_ptr);
  if (encrypt_address64 < 0x8C000000u || encrypt_address64 > 0x8FFFFFFFu) {
    return X_STATUS_INVALID_PARAMETER;
  }
  const uint32_t encrypt_address = static_cast<uint32_t>(encrypt_address64);

  auto encrypt_heap = REX_KERNEL_MEMORY()->LookupHeap(encrypt_address);
  if (!encrypt_heap || encrypt_heap->heap_type() != memory::HeapType::kGuestXex) {
    return X_STATUS_INVALID_PARAMETER;
  }

  REX_KERNEL_MEMORY()->SystemHeapFree(encrypt_address);
  return X_STATUS_SUCCESS;
}

}  // namespace rex::kernel::xboxkrnl

REX_EXPORT(__imp__NtAllocateVirtualMemory, rex::kernel::xboxkrnl::NtAllocateVirtualMemory_entry)
REX_EXPORT(__imp__NtProtectVirtualMemory, rex::kernel::xboxkrnl::NtProtectVirtualMemory_entry)
REX_EXPORT(__imp__NtFreeVirtualMemory, rex::kernel::xboxkrnl::NtFreeVirtualMemory_entry)
REX_EXPORT(__imp__NtQueryVirtualMemory, rex::kernel::xboxkrnl::NtQueryVirtualMemory_entry)
REX_EXPORT(__imp__MmAllocatePhysicalMemoryEx,
           rex::kernel::xboxkrnl::MmAllocatePhysicalMemoryEx_entry)
REX_EXPORT(__imp__MmAllocatePhysicalMemory, rex::kernel::xboxkrnl::MmAllocatePhysicalMemory_entry)
REX_EXPORT(__imp__MmFreePhysicalMemory, rex::kernel::xboxkrnl::MmFreePhysicalMemory_entry)
REX_EXPORT(__imp__MmQueryAddressProtect, rex::kernel::xboxkrnl::MmQueryAddressProtect_entry)
REX_EXPORT(__imp__MmSetAddressProtect, rex::kernel::xboxkrnl::MmSetAddressProtect_entry)
REX_EXPORT(__imp__MmQueryAllocationSize, rex::kernel::xboxkrnl::MmQueryAllocationSize_entry)
REX_EXPORT(__imp__MmQueryStatistics, rex::kernel::xboxkrnl::MmQueryStatistics_entry)
REX_EXPORT(__imp__MmGetPhysicalAddress, rex::kernel::xboxkrnl::MmGetPhysicalAddress_entry)
REX_EXPORT(__imp__MmMapIoSpace, rex::kernel::xboxkrnl::MmMapIoSpace_entry)
REX_EXPORT(__imp__ExAllocatePoolTypeWithTag, rex::kernel::xboxkrnl::ExAllocatePoolTypeWithTag_entry)
REX_EXPORT(__imp__ExAllocatePool, rex::kernel::xboxkrnl::ExAllocatePool_entry)
REX_EXPORT(__imp__ExFreePool, rex::kernel::xboxkrnl::ExFreePool_entry)
REX_EXPORT(__imp__KeGetImagePageTableEntry, rex::kernel::xboxkrnl::KeGetImagePageTableEntry_entry)
REX_EXPORT(__imp__KeLockL2, rex::kernel::xboxkrnl::KeLockL2_entry)
REX_EXPORT(__imp__KeUnlockL2, rex::kernel::xboxkrnl::KeUnlockL2_entry)
REX_EXPORT(__imp__MmCreateKernelStack, rex::kernel::xboxkrnl::MmCreateKernelStack_entry)
REX_EXPORT(__imp__MmDeleteKernelStack, rex::kernel::xboxkrnl::MmDeleteKernelStack_entry)

REX_EXPORT(__imp__ExAllocatePoolWithTag, rex::kernel::xboxkrnl::ExAllocatePoolWithTag_entry)
// (Audit A3, ronda 6, R6-03.) Was a bare stub: r3 came back as the
// block pointer, a bogus non-zero "size".
REX_EXPORT_STUB_RETURN(__imp__ExQueryPoolBlockSize, 0);
REX_EXPORT_STUB(__imp__MmDoubleMapMemory);
REX_EXPORT_STUB(__imp__MmUnmapMemory);
REX_EXPORT(__imp__MmIsAddressValid, rex::kernel::xboxkrnl::MmIsAddressValid_entry)
REX_EXPORT_STUB(__imp__MmLockAndMapSegmentArray);
REX_EXPORT_STUB(__imp__MmLockUnlockBufferPages);
REX_EXPORT_STUB(__imp__MmPersistPhysicalMemoryAllocation);
REX_EXPORT_STUB(__imp__MmSplitPhysicalMemoryAllocation);
REX_EXPORT_STUB(__imp__MmUnlockAndUnmapSegmentArray);
REX_EXPORT_STUB(__imp__MmUnmapIoSpace);
REX_EXPORT(__imp__NtAllocateEncryptedMemory, rex::kernel::xboxkrnl::NtAllocateEncryptedMemory_entry)
REX_EXPORT(__imp__NtFreeEncryptedMemory, rex::kernel::xboxkrnl::NtFreeEncryptedMemory_entry)
REX_EXPORT_STUB(__imp__ExDebugMonitorService);
REX_EXPORT_STUB(__imp__MmDbgReadCheck);
REX_EXPORT_STUB(__imp__MmDbgReleaseAddress);
REX_EXPORT_STUB(__imp__MmDbgWriteCheck);
// (Audit A3, ronda 6, R6-03.) Was a bare stub: r3 came back as the
// page pointer as a "pool type". 0 is the least surprising value
// (return enum unverified; see evidence).
REX_EXPORT_STUB_RETURN(__imp__MmGetPoolPagesType, 0);
REX_EXPORT_STUB(__imp__ExExpansionInstall);
REX_EXPORT_STUB(__imp__ExExpansionCall);
REX_EXPORT_STUB(__imp__MmResetLowestAvailablePages);
