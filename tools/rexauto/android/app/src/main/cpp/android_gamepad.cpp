/**
 * android_gamepad.cpp - SDL3 virtual gamepad fed by the Java touch overlay.
 *
 * The on-screen gamepad (com.rexauto.port.gamepad.*) sends its state
 * through the JNI functions below. They write into a VIRTUAL SDL joystick
 * declared as SDL_JOYSTICK_TYPE_GAMEPAD, so SDL generates standard gamepad
 * events and the runtime's SDL input driver treats the overlay exactly like
 * a physical controller (it opens the device on SDL_EVENT_GAMEPAD_ADDED and
 * feeds the game's XInput API). Zero SDK code is modified by this file.
 *
 * Attach timing is load bearing: SDL_AttachVirtualJoystick() fires
 * SDL_EVENT_GAMEPAD_ADDED once, and the SDK input driver only receives
 * events posted AFTER it installs its SDL_AddEventWatch (inside
 * SDLInputDriver::OnWindowAvailable, which runs during the app's
 * OnInitialize via ReXApp::ConstructRuntime -> InputSystem::AttachWindow).
 * EnsureVirtualPadAttached() is therefore called from android_main right
 * AFTER app->OnInitialize() returns - never earlier, never from Java.
 *
 * Axis conventions (verified against SDL3's virtual gamepad mapping in
 * SDL_virtualjoystick.c + SDL_gamepad.c binding ranges):
 *   - Sticks: raw axis = value * 32767, +Y is DOWN (screen convention
 *     matches SDL's gamepad convention directly).
 *   - Triggers: the virtual mapping binds plain full-range axes to trigger
 *     outputs [0, 32767], i.e. raw -32768 maps to trigger 0 and raw +32767
 *     to trigger 1. Raw = lerp(-32768, +32767, value).
 *
 * @added  deivid22srk, 2026 - Android port
 */

#include "android_gamepad.h"

#include <SDL3/SDL_gamepad.h>
#include <SDL3/SDL_init.h>
#include <SDL3/SDL_joystick.h>

#include <jni.h>

#include <algorithm>
#include <cmath>
#include <mutex>

#include <rex/logging.h>

namespace rexport::gamepad {

namespace {

constexpr int kNumButtons = 16;  // SDL_GAMEPAD_BUTTON_* order, see PadInputBridge
constexpr int kNumAxes = 6;      // LX LY RX RY LT RT
constexpr Uint32 kButtonMask = 0xFFFFu;  // buttons 0..15 valid
constexpr Uint32 kAxisMask = 0x003Fu;    // axes 0..5 valid
// Microsoft/Xbox 360 identity: makes SDL report an xbox360-type gamepad and
// keeps the driver's logs recognizable.
constexpr Uint16 kVendorId = 0x045E;
constexpr Uint16 kProductId = 0x028E;

std::mutex g_mutex;
SDL_Joystick* g_joystick = nullptr;
SDL_JoystickID g_instance = 0;
// R32 pre-attach cache: input during load replays at attach.
bool g_buttons[kNumButtons] = {};
bool g_subsystem_inited = false; // R33 pair Init/Quit
Sint16 g_axes[kNumAxes] = {0, 0, 0, 0, -32768, -32768};

Sint16 StickRaw(float value) {
  if (!std::isfinite(value)) value = 0.0f; // R32 NaN guard
  return static_cast<Sint16>(
      std::lround(std::clamp(value, -1.0f, 1.0f) * 32767.0f));
}

Sint16 TriggerRaw(float value) {
  if (!std::isfinite(value)) value = 0.0f; // R32 NaN guard
  // Raw axis range is [-32768, 32767]; the gamepad layer maps that linearly
  // onto trigger outputs [0, 32767] (see file comment).
  return static_cast<Sint16>(
      std::lround(std::clamp(value, 0.0f, 1.0f) * 65535.0f) - 32768);
}

bool AttachLocked() {
  if (g_joystick) {
    return true;
  }
  // The gamepad subsystem pulls the joystick subsystem in with it.
  if (!SDL_InitSubSystem(SDL_INIT_GAMEPAD)) {
    // R33: no refcount taken on failure
    REXLOG_ERROR("virtual gamepad: SDL_InitSubSystem(SDL_INIT_GAMEPAD) failed: {}",
                 SDL_GetError());
    return false;
  }

  g_subsystem_inited = true;
  SDL_VirtualJoystickDesc desc;
  SDL_INIT_INTERFACE(&desc);
  desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
  desc.naxes = kNumAxes;
  desc.nbuttons = kNumButtons;
  desc.button_mask = kButtonMask;
  desc.axis_mask = kAxisMask;
  desc.vendor_id = kVendorId;
  desc.product_id = kProductId;
  desc.name = "Child of Light Touch Pad";

  g_instance = SDL_AttachVirtualJoystick(&desc);
  if (!g_instance) {
    REXLOG_ERROR("virtual gamepad: SDL_AttachVirtualJoystick failed: {}",
                 SDL_GetError());
    SDL_QuitSubSystem(SDL_INIT_GAMEPAD); g_subsystem_inited = false;
    return false;
  }
  g_joystick = SDL_OpenJoystick(g_instance);
  if (!g_joystick) {
    REXLOG_ERROR("virtual gamepad: SDL_OpenJoystick({}) failed: {}", g_instance,
                 SDL_GetError());
    SDL_DetachVirtualJoystick(g_instance);
    g_instance = 0;
    SDL_QuitSubSystem(SDL_INIT_GAMEPAD); g_subsystem_inited = false;
    return false;
  }
  // R32: replay pre-attach cache (rest values if untouched).
  for (int b = 0; b < kNumButtons; ++b)
    SDL_SetJoystickVirtualButton(g_joystick, b, g_buttons[b]);
  for (int a = 0; a < kNumAxes; ++a)
    SDL_SetJoystickVirtualAxis(g_joystick, a, g_axes[a]);
  REXLOG_INFO("virtual gamepad: attached (instance {}, {} buttons, {} axes)",
              static_cast<unsigned>(g_instance), kNumButtons, kNumAxes);
  return true;
}

}  // namespace

bool EnsureVirtualPadAttached() {
  std::lock_guard<std::mutex> guard(g_mutex);
  return AttachLocked();
}

// R33: detach on exit so a second RunAndroidApp in this process gets a
// fresh SDL_EVENT_GAMEPAD_ADDED and no stale held input replays.
void DetachVirtualPad() {
  std::lock_guard<std::mutex> guard(g_mutex);
  if (g_joystick) { SDL_CloseJoystick(g_joystick); g_joystick = nullptr; }
  if (g_instance) { SDL_DetachVirtualJoystick(g_instance); g_instance = 0; }
  for (int b = 0; b < kNumButtons; ++b) g_buttons[b] = false;
  g_axes[0] = g_axes[1] = g_axes[2] = g_axes[3] = 0;
  g_axes[4] = g_axes[5] = -32768;
  if (g_subsystem_inited) { SDL_QuitSubSystem(SDL_INIT_GAMEPAD); g_subsystem_inited = false; }
  REXLOG_INFO("virtual gamepad: detached");
}

}  // namespace rexport::gamepad

// ---------------------------------------------------------------------------
// JNI entry points (called from the UI thread by the Java overlay)
// ---------------------------------------------------------------------------

extern "C" {

JNIEXPORT void JNICALL
Java_com_rexauto_port_gamepad_PadInputBridge_nativeSetButton(
    JNIEnv* /*env*/, jclass /*clazz*/, jint button, jboolean down) {
  std::lock_guard<std::mutex> guard(rexport::gamepad::g_mutex);
  if (button < 0 || button >= rexport::gamepad::kNumButtons) return;
  rexport::gamepad::g_buttons[button] = down == JNI_TRUE; // R32 cache
  if (!rexport::gamepad::g_joystick) return;
  SDL_SetJoystickVirtualButton(rexport::gamepad::g_joystick,
                               static_cast<int>(button), down == JNI_TRUE);
  return;
}

JNIEXPORT void JNICALL
Java_com_rexauto_port_gamepad_PadInputBridge_nativeSetStick(
    JNIEnv* /*env*/, jclass /*clazz*/, jint stick, jfloat x, jfloat y) {
  std::lock_guard<std::mutex> guard(rexport::gamepad::g_mutex);
  if (stick < 0 || stick > 1) return;
  const int base = (stick == 0) ? 0 : 2;
  rexport::gamepad::g_axes[base + 0] = rexport::gamepad::StickRaw(x);
  rexport::gamepad::g_axes[base + 1] = rexport::gamepad::StickRaw(y);
  if (!rexport::gamepad::g_joystick) return;
  SDL_SetJoystickVirtualAxis(rexport::gamepad::g_joystick, base + 0,
                             rexport::gamepad::g_axes[base + 0]);
  SDL_SetJoystickVirtualAxis(rexport::gamepad::g_joystick, base + 1,
                             rexport::gamepad::g_axes[base + 1]);
  return;
}

JNIEXPORT void JNICALL
Java_com_rexauto_port_gamepad_PadInputBridge_nativeSetTrigger(
    JNIEnv* /*env*/, jclass /*clazz*/, jint trigger, jfloat value) {
  std::lock_guard<std::mutex> guard(rexport::gamepad::g_mutex);
  if (trigger < 0 || trigger > 1) return;
  const int axis = (trigger == 0) ? 4 : 5;
  rexport::gamepad::g_axes[axis] = rexport::gamepad::TriggerRaw(value);
  if (!rexport::gamepad::g_joystick) return;
  SDL_SetJoystickVirtualAxis(rexport::gamepad::g_joystick, axis,
                             rexport::gamepad::g_axes[axis]);
  return;
}

}  // extern "C"
