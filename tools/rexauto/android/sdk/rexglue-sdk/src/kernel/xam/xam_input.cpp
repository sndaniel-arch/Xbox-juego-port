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

#include <chrono>
#include <string>

#include <rex/input/input.h>
#include <rex/input/input_system.h>
#include <rex/kernel/xam/private.h>
#include <rex/logging.h>
#include <rex/memory/utils.h>
#include <rex/diagnostics/scene_diag.h>
#include <rex/hook.h>
#include <rex/types.h>
#include <rex/runtime.h>
#include <rex/system/kernel_state.h>
#include <rex/system/xtypes.h>

#pragma GCC diagnostic ignored "-Wunused-parameter"

namespace rex {
namespace kernel {
namespace xam {
using namespace rex::system;

using rex::input::X_INPUT_CAPABILITIES;
using rex::input::X_INPUT_KEYSTROKE;
using rex::input::X_INPUT_STATE;
using rex::input::X_INPUT_VIBRATION;

constexpr uint32_t XINPUT_FLAG_GAMEPAD = 0x01;
constexpr uint32_t XINPUT_FLAG_ANY_USER = 1 << 30;

rex::input::InputSystem* input_system() {
  return static_cast<rex::input::InputSystem*>(REX_KERNEL_STATE()->emulator()->input_system());
}

// (Hunt v1.4.6, ronda 8, A3-R8-05.) This file had no range helper:
// every entry below only NULL-checked its guest pointers, and
// TranslateVirtual never validates or returns null, so a wild
// pointer SIGSEGVd the host. Same heap validation as A3-R4-07
// (xam_app.cpp): reject a range that wraps past 4 GiB, starts or
// ends outside any heap, or spans heaps of different kinds (or
// two physical heaps); inside a single heap require the pages to
// be accessible; across a heap boundary validate both ends
// (A3-R8-13).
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

// (Diagnóstico R38, caza del disparador R36, informe Groq §7.)
// Lee un u32 big-endian de la RAM del guest por el camino existente
// REX_KERNEL_MEMORY()->TranslateVirtual + rex::memory::load_and_swap
// (idioma de xmp_app.cpp:410; 0x82CFE868 y 0x82D13E40 caen en el heap
// v80000000 de Memory::LookupHeap, así que TranslateVirtual resuelve).
// Devuelve false si el rango no es legible (GuestRangeReadable, mismo
// helper de este archivo): nunca se desreferencia un puntero guest sin
// validar, para no SIGSEGVar el host.
static bool GuestReadU32(uint32_t guest_address, uint32_t& out) {
  if (!GuestRangeReadable(guest_address, sizeof(uint32_t))) {
    return false;
  }
  out = rex::memory::load_and_swap<uint32_t>(
      REX_KERNEL_MEMORY()->TranslateVirtual(guest_address));
  return true;
}

// (R38 extendido, informe causa raiz 8.2.) Analogo de GuestReadU32 para
// un byte: el flag 0x82CE9DF6 es 1 B. load_and_swap<uint8_t> es identidad
// (sin bytes que permutar); la validacion de rango es la misma.
static bool GuestReadU8(uint32_t guest_address, uint8_t& out) {
  if (!GuestRangeReadable(guest_address, sizeof(uint8_t))) {
    return false;
  }
  out = rex::memory::load_and_swap<uint8_t>(
      REX_KERNEL_MEMORY()->TranslateVirtual(guest_address));
  return true;
}


void XamResetInactivity_entry() {
  // Do we need to do anything?
}

u32 XamEnableInactivityProcessing_entry(u32 unk, u32 enable) {
  return X_ERROR_SUCCESS;
}

// https://msdn.microsoft.com/en-us/library/windows/desktop/microsoft.directx_sdk.reference.xinputgetcapabilities(v=vs.85).aspx
u32 XamInputGetCapabilities_entry(u32 user_index, u32 flags, ppc_ptr_t<X_INPUT_CAPABILITIES> caps) {
  REXKRNL_TRACE("[XAM] XamInputGetCapabilities called: user={}, flags=0x{:X}", (uint32_t)user_index,
                (uint32_t)flags);
  if (!caps) {
    return X_ERROR_BAD_ARGUMENTS;
  }

  if ((flags & 0xFF) && (flags & XINPUT_FLAG_GAMEPAD) == 0) {
    // Ignore any query for other types of devices.
    return X_ERROR_DEVICE_NOT_CONNECTED;
  }

  // (Hunt v1.4.6, ronda 8, A3-R8-05.) The driver memsets the whole
  // 20-byte capabilities struct through this pointer.
  if (!GuestRangeWritable(caps.guest_address(), sizeof(X_INPUT_CAPABILITIES))) {
    return X_ERROR_BAD_ARGUMENTS;
  }

  uint32_t actual_user_index = user_index;
  if ((actual_user_index & 0xFF) == 0xFF || (flags & XINPUT_FLAG_ANY_USER)) {
    // Always pin user to 0.
    actual_user_index = 0;
  }

  auto* is = input_system();
  return is->GetCapabilities(actual_user_index, flags, caps);
}

u32 XamInputGetCapabilitiesEx_entry(u32 unk, u32 user_index, u32 flags,
                                    ppc_ptr_t<X_INPUT_CAPABILITIES> caps) {
  if (!caps) {
    return X_ERROR_BAD_ARGUMENTS;
  }

  if ((flags & 0xFF) && (flags & XINPUT_FLAG_GAMEPAD) == 0) {
    // Ignore any query for other types of devices.
    return X_ERROR_DEVICE_NOT_CONNECTED;
  }

  uint32_t actual_user_index = user_index;
  if ((actual_user_index & 0xFF) == 0xFF || (flags & XINPUT_FLAG_ANY_USER)) {
    // Always pin user to 0.
    actual_user_index = 0;
  }

  (void)unk;  // Unused in this implementation
  // (Hunt v1.4.6, ronda 8, A3-R8-05.) See GetCapabilities above.
  if (!GuestRangeWritable(caps.guest_address(), sizeof(X_INPUT_CAPABILITIES))) {
    return X_ERROR_BAD_ARGUMENTS;
  }
  auto* is = input_system();
  return is->GetCapabilities(actual_user_index, flags, caps);
}

// https://msdn.microsoft.com/en-us/library/windows/desktop/microsoft.directx_sdk.reference.xinputgetstate(v=vs.85).aspx
u32 XamInputGetState_entry(u32 user_index, u32 flags, ppc_ptr_t<X_INPUT_STATE> input_state) {
  // Games call this with a NULL state ptr, probably as a query.
  static int call_count = 0;
  if (++call_count <= 5) {
    REXKRNL_TRACE("[XAM] XamInputGetState called: user={}, flags=0x{:X}", (uint32_t)user_index,
                  (uint32_t)flags);
  }

  if ((flags & 0xFF) && (flags & XINPUT_FLAG_GAMEPAD) == 0) {
    // Ignore any query for other types of devices.
    return X_ERROR_DEVICE_NOT_CONNECTED;
  }

  uint32_t actual_user_index = user_index;
  if ((actual_user_index & 0xFF) == 0xFF || (flags & XINPUT_FLAG_ANY_USER)) {
    // Always pin user to 0.
    actual_user_index = 0;
  }

  // (Hunt v1.4.6, ronda 8, A3-R8-05.) GetState writes the 16-byte
  // state when the pointer is non-NULL (NULL is a deliberate query
  // and stays allowed, R-01); validate only a non-NULL pointer.
  if (input_state &&
      !GuestRangeWritable(input_state.guest_address(), sizeof(X_INPUT_STATE))) {
    return X_ERROR_BAD_ARGUMENTS;
  }
  auto* is = input_system();
  u32 result = is->GetState(actual_user_index, input_state);
  // (Diagnóstico R33c: qué recibe el juego en su XINPUT_STATE. Cierra la
  // pregunta de si los botones llegan al guest: si aquí sale buttons!=0
  // cuando pulsa, el juego lo recibe y el título lo ignora; si sale 0
  // siempre, el estado se pierde entre el driver y el guest.)
  {
    static int diag_calls = 0;
    static int diag_nonzero = 0;
    diag_calls++;
    uint32_t buttons = 0;
    uint32_t packet = 0;
    if (input_state) {
      buttons = (uint32_t)input_state->gamepad.buttons;
      packet = (uint32_t)input_state->packet_number;
    }
    if (diag_calls <= 5 || (buttons != 0 && diag_nonzero < 20)) {
      if (buttons != 0) {
        diag_nonzero++;
      }
      REXLOG_INFO("XAM HID: GetState returned: user={}, result=0x{:X}, buttons=0x{:X}, packet={}",
                  actual_user_index, result, buttons, packet);
    }

    // (Diagnóstico R35-A: ¿llega la pulsación a la capa de acciones en la
    // pantalla del bosque? Flanco de subida de A / START en lo que el
    // runtime entrega al guest. Es un proxy válido del estado 3 del juego:
    // el poller copia este GetState en la matriz de 32 estados cada frame
    // (sub_82B536C0 -> sub_82B53628 -> sub_82B53B48) y el bucle de
    // transición deriva el estado 3 de los valores crudos
    // (sub_82B51C58, .49.cpp:32317-32362). Un botón mantenido genera UN
    // solo flanco; un botón atascado en 1, uno al arrancar.)
    {
      static uint32_t prev_buttons[4] = {0, 0, 0, 0};
      const uint32_t slot = actual_user_index & 3;
      const uint32_t rising = buttons & ~prev_buttons[slot];
      prev_buttons[slot] = buttons;
      if (rising & static_cast<uint32_t>(rex::input::X_INPUT_GAMEPAD_A)) {
        rex::diagnostics::SceneDiag().a_edges.fetch_add(1, std::memory_order_relaxed);
        REXLOG_INFO("XAM HID: Confirm edge: A down (buttons=0x{:X}, packet={})",
                    buttons, packet);
      }
      if (rising & static_cast<uint32_t>(rex::input::X_INPUT_GAMEPAD_START)) {
        rex::diagnostics::SceneDiag().start_edges.fetch_add(1, std::memory_order_relaxed);
        REXLOG_INFO("XAM HID: Confirm edge: START down (buttons=0x{:X}, packet={})",
                    buttons, packet);
      }
    }
  }
  // (Diagnóstico R38, caza del disparador R36, informe Groq §7: sondeo
  // de RAM del guest a 1 Hz, lado entrada. Decide en UN test en qué
  // corte estamos: si [acción+20] llega a 3 tras pulsar A, si el estado
  // crudo device+172 llega a 3 pero la tabla no, o si ni el crudo llega
  // a 3 pese a que GetState sigue corriendo. Solo lectura + log; no
  // cambia ninguna lógica, timing ni flujo.)
  {
    static uint32_t diag_getstate_total = 0;
    static uint32_t diag_getstate_reported = 0;
    static auto last_act_log = std::chrono::steady_clock::now();
    static bool act3_logged = false;
    diag_getstate_total++;
    const auto now = std::chrono::steady_clock::now();
    if (now - last_act_log >= std::chrono::seconds(1)) {
      last_act_log = now;
      const uint32_t getstate_n = diag_getstate_total - diag_getstate_reported;
      diag_getstate_reported = diag_getstate_total;
      // Tabla de acciones: 20 entradas x 32 B en guest 0x82CFE868;
      // estado en +20, segundo valor en +24 (u32, big-endian).
      constexpr uint32_t kActionTable = 0x82CFE868;
      uint32_t act20[20] = {};
      uint32_t act24[20] = {};
      bool table_ok = true;
      for (int i = 0; i < 20; ++i) {
        if (!GuestReadU32(kActionTable + i * 32 + 20, act20[i]) ||
            !GuestReadU32(kActionTable + i * 32 + 24, act24[i])) {
          table_ok = false;
          break;
        }
      }
      // Estado crudo del dispositivo 0: puntero del manager en guest
      // 0x82D13E40, dispositivos en manager+2944, estado en device+172.
      // manager==0 significa que la puerta *(0x82D13E40)==0 salta el
      // updater (sub_82A4E688, .79.cpp:27112-27122): se registra como
      // "none", distinto de "?" (rango no legible).
      uint32_t manager = 0;
      uint32_t raw172 = 0;
      bool raw_ok = false;
      if (GuestReadU32(0x82D13E40, manager) && manager != 0) {
        raw_ok = GuestReadU32(manager + 2944 + 172, raw172);
      }
      const std::string raw_str =
          raw_ok ? std::to_string(raw172) : (manager == 0 ? "none" : "?");
      if (!table_ok) {
        REXLOG_INFO("R38 ACT: t={} getstate={} raw172=[{}] act20=[?] act24=[?]",
                    rex::diagnostics::SceneDiagNowMs(), getstate_n, raw_str);
      } else {
        std::string act20_str;
        std::string act24_str;
        for (int i = 0; i < 20; ++i) {
          if (i != 0) {
            act20_str += ' ';
            act24_str += ' ';
          }
          act20_str += std::to_string(act20[i]);
          act24_str += std::to_string(act24[i]);
        }
        REXLOG_INFO("R38 ACT: t={} getstate={} raw172=[{}] act20=[{}] act24=[{}]",
                    rex::diagnostics::SceneDiagNowMs(), getstate_n, raw_str, act20_str,
                    act24_str);
        if (!act3_logged) {
          for (int i = 0; i < 20; ++i) {
            if (act20[i] == 3) {
              act3_logged = true;
              REXLOG_INFO("R38 ACT3: idx={}", i);
              break;
            }
          }
        }
      }
      // (R38 extendido, informe causa raiz 8.2: 3 direcciones fijas que
      // deciden la capa 1 y el flag. Mismo patron GuestReadU32/U8; "?"
      // = rango no legible. 1 Hz, junto al R38 ACT.)
      // flag 0x82CE9DF6 (1 B): su escritor nunca se encontro; si vale 1
      // en algun momento, la pista del flag vuelve. global 0x82D17754
      // (puerta A del ctor): debe valer 0 siempre antes del arreglo y
      // seguir 0 despues (el arreglo no lo escribe, lo salta). flag de
      // avance [0x82D1529C+192] (4 B): 1 = el camino 4D70 llego a
      // escribirlo y pidio SetState(4); 0 = nunca avanzo.
      uint8_t flag_9df6 = 0;
      const bool flag_ok = GuestReadU8(0x82CE9DF6, flag_9df6);
      uint32_t gate_a = 0;
      const bool gate_a_ok = GuestReadU32(0x82D17754, gate_a);
      uint32_t adv_flag = 0;
      const bool adv_ok = GuestReadU32(0x82D1529C + 192, adv_flag);
      REXLOG_INFO("R38 FIX: t={} getstate={} flag={} gateA={} adv={}",
                  rex::diagnostics::SceneDiagNowMs(), getstate_n,
                  flag_ok ? std::to_string(flag_9df6) : std::string("?"),
                  gate_a_ok ? std::to_string(gate_a) : std::string("?"),
                  adv_ok ? std::to_string(adv_flag) : std::string("?"));
    }
  }
  return result;
}

// https://msdn.microsoft.com/en-us/library/windows/desktop/microsoft.directx_sdk.reference.xinputsetstate(v=vs.85).aspx
u32 XamInputSetState_entry(u32 user_index, u32 unk, ppc_ptr_t<X_INPUT_VIBRATION> vibration) {
  if (!vibration) {
    return X_ERROR_BAD_ARGUMENTS;
  }
  // (Hunt v1.4.6, ronda 8, A3-R8-05.) The 4-byte vibration struct
  // is read by the driver below.
  if (!GuestRangeReadable(vibration.guest_address(), sizeof(X_INPUT_VIBRATION))) {
    return X_ERROR_BAD_ARGUMENTS;
  }

  uint32_t actual_user_index = user_index;
  if ((user_index & 0xFF) == 0xFF) {
    // Always pin user to 0.
    actual_user_index = 0;
  }

  (void)unk;  // Unused in this implementation
  auto* is = input_system();
  return is->SetState(actual_user_index, vibration);
}

// https://msdn.microsoft.com/en-us/library/windows/desktop/microsoft.directx_sdk.reference.xinputgetkeystroke(v=vs.85).aspx
u32 XamInputGetKeystroke_entry(u32 user_index, u32 flags, ppc_ptr_t<X_INPUT_KEYSTROKE> keystroke) {
  // https://github.com/CodeAsm/ffplay360/blob/master/Common/AtgXime.cpp
  // user index = index or XUSER_INDEX_ANY
  // flags = XINPUT_FLAG_GAMEPAD (| _ANYUSER | _ANYDEVICE)

  if (!keystroke) {
    return X_ERROR_BAD_ARGUMENTS;
  }

  if ((flags & 0xFF) && (flags & XINPUT_FLAG_GAMEPAD) == 0) {
    // Ignore any query for other types of devices.
    return X_ERROR_DEVICE_NOT_CONNECTED;
  }

  uint32_t actual_user_index = user_index;
  if ((actual_user_index & 0xFF) == 0xFF || (flags & XINPUT_FLAG_ANY_USER)) {
    // Always pin user to 0.
    actual_user_index = 0;
  }

  // (Hunt v1.4.6, ronda 8, A3-R8-05.) The 8-byte keystroke is
  // written by the driver below.
  if (!GuestRangeWritable(keystroke.guest_address(), sizeof(X_INPUT_KEYSTROKE))) {
    return X_ERROR_BAD_ARGUMENTS;
  }
  auto* is = input_system();
  return is->GetKeystroke(actual_user_index, flags, keystroke);
}

// Same as non-ex, just takes a pointer to user index.
u32 XamInputGetKeystrokeEx_entry(mapped_u32 user_index_ptr, u32 flags,
                                 ppc_ptr_t<X_INPUT_KEYSTROKE> keystroke) {
  if (!keystroke) {
    return X_ERROR_BAD_ARGUMENTS;
  }
  // (Audit A3, ronda 6, R6-06.) user_index_ptr is read on entry and
  // written back on success; a NULL one used to read/write guest
  // address 0. Same error code as the keystroke guard just above.
  if (!user_index_ptr) {
    return X_ERROR_BAD_ARGUMENTS;
  }

  if ((flags & 0xFF) && (flags & XINPUT_FLAG_GAMEPAD) == 0) {
    // Ignore any query for other types of devices.
    return X_ERROR_DEVICE_NOT_CONNECTED;
  }

  // (Hunt v1.4.6, ronda 8, A3-R8-05.) Same function as above for
  // the keystroke; user_index_ptr is additionally read here and
  // written back on success (4 bytes both ways).
  if (!GuestRangeWritable(keystroke.guest_address(), sizeof(X_INPUT_KEYSTROKE)) ||
      !GuestRangeWritable(user_index_ptr.guest_address(), sizeof(uint32_t))) {
    return X_ERROR_BAD_ARGUMENTS;
  }

  uint32_t user_index = *user_index_ptr;
  if ((user_index & 0xFF) == 0xFF || (flags & XINPUT_FLAG_ANY_USER)) {
    // Always pin user to 0.
    user_index = 0;
  }

  auto* is = input_system();
  auto result = is->GetKeystroke(user_index, flags, keystroke);
  if (XSUCCEEDED(result)) {
    *user_index_ptr = keystroke->user_index;
  }
  return result;
}

i32 XamUserGetDeviceContext_entry(u32 user_index, u32 unk, mapped_u32 out_ptr) {
  // (Audit A3, ronda 6, R6-06.) A NULL out_ptr used to write 0 to
  // guest address 0.
  if (!out_ptr) {
    return X_E_INVALIDARG;
  }
  // (Hunt v1.4.6, ronda 9, A3-R9-13.) *out_ptr is written
  // unconditionally below with only the NULL check above; a wild
  // pointer SIGSEGVs the host on the 4-byte write. Same pattern as
  // GetCapabilities/GetState in this file (R8-05).
  if (!GuestRangeWritable(out_ptr.guest_address(), sizeof(uint32_t))) {
    return X_E_INVALIDARG;
  }

  // Games check the result - usually with some masking.
  // If this function fails they assume zero, so let's fail AND
  // set zero just to be safe.
  *out_ptr = 0;
  if (!user_index || (user_index & 0xFF) == 0xFF) {
    return X_E_SUCCESS;
  } else {
    return X_E_DEVICE_NOT_CONNECTED;
  }
}

}  // namespace xam
}  // namespace kernel
}  // namespace rex

REX_EXPORT(__imp__XamResetInactivity, rex::kernel::xam::XamResetInactivity_entry)
REX_EXPORT(__imp__XamEnableInactivityProcessing,
           rex::kernel::xam::XamEnableInactivityProcessing_entry)
REX_EXPORT(__imp__XamInputGetCapabilities, rex::kernel::xam::XamInputGetCapabilities_entry)
REX_EXPORT(__imp__XamInputGetCapabilitiesEx, rex::kernel::xam::XamInputGetCapabilitiesEx_entry)
REX_EXPORT(__imp__XamInputGetState, rex::kernel::xam::XamInputGetState_entry)
REX_EXPORT(__imp__XamInputSetState, rex::kernel::xam::XamInputSetState_entry)
REX_EXPORT(__imp__XamInputGetKeystroke, rex::kernel::xam::XamInputGetKeystroke_entry)
REX_EXPORT(__imp__XamInputGetKeystrokeEx, rex::kernel::xam::XamInputGetKeystrokeEx_entry)
REX_EXPORT(__imp__XamUserGetDeviceContext, rex::kernel::xam::XamUserGetDeviceContext_entry)

REX_EXPORT_STUB(__imp__XamInputControl);
REX_EXPORT_STUB(__imp__XamInputEnableAutobind);
REX_EXPORT_STUB(__imp__XamInputGetDeviceStats);
REX_EXPORT_STUB(__imp__XamInputGetFailedConnectionOrBind);
REX_EXPORT_STUB(__imp__XamInputGetKeyLocks);
REX_EXPORT_STUB(__imp__XamInputGetKeystrokeHud);
REX_EXPORT_STUB(__imp__XamInputGetKeystrokeHudEx);
REX_EXPORT_STUB(__imp__XamInputGetUserVibrationLevel);
REX_EXPORT_STUB(__imp__XamInputNonControllerGetRaw);
REX_EXPORT_STUB(__imp__XamInputNonControllerGetRawEx);
REX_EXPORT_STUB(__imp__XamInputNonControllerSetRaw);
REX_EXPORT_STUB(__imp__XamInputNonControllerSetRawEx);
REX_EXPORT_STUB(__imp__XamInputRawState);
REX_EXPORT_STUB(__imp__XamInputResetLayoutKeyboard);
REX_EXPORT_STUB(__imp__XamInputSendStayAliveRequest);
REX_EXPORT_STUB(__imp__XamInputSendXenonButtonPress);
REX_EXPORT_STUB(__imp__XamInputSetKeyLocks);
REX_EXPORT_STUB(__imp__XamInputSetKeyboardTranslationHud);
REX_EXPORT_STUB(__imp__XamInputSetLayoutKeyboard);
REX_EXPORT_STUB(__imp__XamInputSetMinMaxAuthDelay);
REX_EXPORT_STUB(__imp__XamInputSetTextMessengerIndicator);
REX_EXPORT_STUB(__imp__XamInputToggleKeyLocks);
