/**
 * android_gamepad.h - SDL3 virtual gamepad for the on-screen touch overlay.
 *
 * Tracked in this repo (antes solo existia en el arbol upstream de rexauto
 * y el overlay de CI lo heredaba; sin el, android_gamepad.cpp y
 * android_main.cpp no compilan: 'android_gamepad.h' file not found).
 *
 * @added  deivid22srk, 2026 - Android port
 */

#pragma once

namespace rexport::gamepad {

/**
 * Attaches the virtual gamepad (idempotent, thread-safe). MUST be called
 * only after the runtime app's OnInitialize() returned - see the timing
 * comment in android_gamepad.cpp.
 *
 * @return true when the virtual pad is live.
 */
bool EnsureVirtualPadAttached();

/** Detaches the virtual gamepad on exit (R33). Idempotent. */
void DetachVirtualPad();

}  // namespace rexport::gamepad
