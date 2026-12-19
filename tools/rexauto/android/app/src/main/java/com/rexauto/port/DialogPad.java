package com.rexauto.port;
import android.app.AlertDialog;
import android.content.Context;
import android.view.KeyEvent;
import android.view.View;
import android.widget.Button;
/** R10/R11: A/B/Esc in every dialog + safe initial focus. Dialogs are
 *  separate windows; Activity dispatchKeyEvent never sees their keys.
 *  B cancels, EXCEPT dialogs where cancel means finish() (crash/driver
 *  guards): those use applyBToNegative so B = continue, never kill. */
public final class DialogPad {
    private DialogPad() {}
    // R28: post-dismiss guard timestamp (double-tap through dialogs).
    private static volatile long sLastDismissAt;
    public static boolean recentlyDismissed() {
        return android.os.SystemClock.uptimeMillis() - sLastDismissAt < 300;
    }
    /** R29: explicit safe-button mark for inverted dialogs. */
    public static void markSafeButton(AlertDialog d, int which) {
        if (d.getWindow() != null) d.getWindow().getDecorView().setTag(0xC020, which);
    }
    /** R28/R29: marked safe first; lone positive is safe by being alone. */
    static Button safeButton(AlertDialog d) {
        if (d.getWindow() != null) {
            Object m = d.getWindow().getDecorView().getTag(0xC020);
            if (m instanceof Integer) {
                Button b = d.getButton((Integer) m);
                if (b != null && b.isEnabled()) return b;
                if (b != null) return null; // safe disabled: never fall to destructive
            }
        }
        Button neg = d.getButton(AlertDialog.BUTTON_NEGATIVE);
        if (neg != null && neg.isEnabled()) return neg;
        Button neu = d.getButton(AlertDialog.BUTTON_NEUTRAL);
        if (neu != null && neu.isEnabled()) return neu;
        Button pos = d.getButton(AlertDialog.BUTTON_POSITIVE);
        if (pos != null && pos.isEnabled()
                && d.getButton(AlertDialog.BUTTON_NEGATIVE) == null
                && d.getButton(AlertDialog.BUTTON_NEUTRAL) == null) return pos;
        return null;
    }
    public static AlertDialog.Builder builder(Context c, int theme) {
        return new AlertDialog.Builder(c, theme) {
            @Override public AlertDialog create() { AlertDialog d = super.create(); apply(d); return d; }
            @Override public AlertDialog show() {
                AlertDialog d = create(); d.show(); return d;
            }
        };
    }
    public static void apply(AlertDialog d) { apply(d, false); }
    public static void applyBToNegative(AlertDialog d) { apply(d, true); }
    private static void apply(AlertDialog d, boolean bToNegative) {
        // R18: dialogs are separate windows; keep them out of the
        // display cutout on either landscape side.
        if (d.getWindow() != null) {
            android.view.WindowManager.LayoutParams lp = d.getWindow().getAttributes();
            lp.layoutInDisplayCutoutMode =
                android.view.WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_NEVER;
            d.getWindow().setAttributes(lp);
        }
        if (d.getWindow() == null) return; // R26: no window, nothing to arm
        View decor = d.getWindow().getDecorView();
        if (Boolean.TRUE.equals(decor.getTag(0xC01D))) { decor.setTag(0xC01E, bToNegative); return; }
        decor.setTag(0xC01D, Boolean.TRUE); decor.setTag(0xC01E, bToNegative);
        decor.setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
        // R23: callers overwrite OnShowListener and buttons consume
        // touches before decor listener, so arm on attach and disable
        // dialog buttons for 300ms (double-tap through dialogs).
        decor.addOnAttachStateChangeListener(
            new View.OnAttachStateChangeListener() {
                @Override public void onViewAttachedToWindow(View v) {
                    Button[] bs = {d.getButton(AlertDialog.BUTTON_POSITIVE),
                        d.getButton(AlertDialog.BUTTON_NEGATIVE),
                        d.getButton(AlertDialog.BUTTON_NEUTRAL)};
                    // R24: never touch enabled: callers hold destructive/
                    // gate buttons disabled 900ms. Intercept touches only.
                    long armedAt = android.os.SystemClock.uptimeMillis();
                    v.setTag(0xC01F, armedAt);
                    // R28: overlay consumer covers lists/switches/sliders
                    // too (children consumed before decor listener).
                    if (v instanceof android.widget.FrameLayout) {
                        View guard = new View(v.getContext());
                        guard.setFocusable(false); guard.setClickable(true);
                        guard.setOnTouchListener((gv, ev) -> true);
                        ((android.widget.FrameLayout) v).addView(guard,
                            new android.widget.FrameLayout.LayoutParams(-1, -1));
                        v.postDelayed(() -> {
                            if (guard.getParent() instanceof android.view.ViewGroup)
                                ((android.view.ViewGroup) guard.getParent()).removeView(guard);
                        }, 300);
                    } else {
                        v.setOnTouchListener((view, ev) ->
                            android.os.SystemClock.uptimeMillis() - armedAt < 300);
                        for (Button b : bs) if (b != null) b.setOnTouchListener((btn, ev) ->
                            android.os.SystemClock.uptimeMillis() - armedAt < 300);
                    }
                    v.postDelayed(() -> {
                        if (!d.isShowing()) return;
                        Button safe = safeButton(d);
                        // R32: reaffirm safe focus unless focus is on a
                        // non-button control the user may be adjusting.
                        View f = d.getCurrentFocus();
                        if (safe != null && (f == null || f instanceof Button)) safe.requestFocus();
                    }, 300);
                }
                @Override public void onViewDetachedFromWindow(View v) { sLastDismissAt = android.os.SystemClock.uptimeMillis(); }
            });
        d.setOnKeyListener((dlg, k, e) -> {
            // R28: key guard during the 300ms arm window.
            Object armed = decor.getTag(0xC01F);
            if (armed instanceof Long && e.getAction() == KeyEvent.ACTION_DOWN
                    && android.os.SystemClock.uptimeMillis() - (Long) armed < 300
                    && (k == KeyEvent.KEYCODE_BUTTON_A || k == KeyEvent.KEYCODE_BUTTON_B
                        || k == KeyEvent.KEYCODE_DPAD_CENTER || k == KeyEvent.KEYCODE_ENTER
                        || k == KeyEvent.KEYCODE_NUMPAD_ENTER || k == KeyEvent.KEYCODE_SPACE
                        || k == KeyEvent.KEYCODE_DPAD_UP || k == KeyEvent.KEYCODE_DPAD_DOWN
                        || k == KeyEvent.KEYCODE_DPAD_LEFT || k == KeyEvent.KEYCODE_DPAD_RIGHT
                        || k == KeyEvent.KEYCODE_BACK || k == KeyEvent.KEYCODE_ESCAPE)) // R32
                return true;
            if (k == KeyEvent.KEYCODE_BUTTON_B || k == KeyEvent.KEYCODE_ESCAPE
                    || (Boolean.TRUE.equals(decor.getTag(0xC01E)) && k == KeyEvent.KEYCODE_BACK)) {
                if (e.getAction() != KeyEvent.ACTION_DOWN) return true;
                if (e.getRepeatCount() > 0) return true; // held B never cancels a guard
                if (Boolean.TRUE.equals(decor.getTag(0xC01E))) {
                    Button neg = d.getButton(AlertDialog.BUTTON_NEGATIVE);
                    if (neg != null && neg.isEnabled()) neg.performClick();
                    return true; // never cancel: cancel means finish()
                }
                d.cancel(); return true;
            }
            if ((k == KeyEvent.KEYCODE_BUTTON_A || k == KeyEvent.KEYCODE_DPAD_CENTER
                    || k == KeyEvent.KEYCODE_ENTER || k == KeyEvent.KEYCODE_NUMPAD_ENTER
                    || k == KeyEvent.KEYCODE_SPACE)
                    && (e.getAction() != KeyEvent.ACTION_DOWN || e.getRepeatCount() > 0))
                return true; // R39 repeats/up of any confirm key never leak
            if (e.getAction() != KeyEvent.ACTION_DOWN || e.getRepeatCount() > 0) return false;
            if (k == KeyEvent.KEYCODE_BUTTON_A) {
                View f = d.getCurrentFocus();
                boolean actionable = f instanceof Button
                        || f instanceof android.widget.CheckBox
                        || f instanceof android.widget.Switch
                        || f instanceof android.widget.Spinner
                        || f instanceof android.widget.ListView
                        || f instanceof android.widget.SeekBar
                        || f instanceof android.widget.EditText; // R40 A never jumps from text to Cancel
                if (f == null || !f.isEnabled() || !actionable) {
                    // R12/R28: only move focus; never click in same press.
                    Button safe = safeButton(d);
                    if (safe != null) safe.requestFocus();
                    return true;
                }
                if (f != null && f.isEnabled() && f.isClickable()) {
                    f.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_CENTER));
                    f.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_DPAD_CENTER));
                    return true;
                }
            }
            return false;
        });
        // R11 safe initial focus: negative (cancel/safe) when present,
        // else neutral, never the destructive positive by default.
        // Focus handled on attach above; never focus lone positive
        // (it can be destructive/finish).
    }
    /** Explicit safe focus for custom-view dialogs. */
    public static void safeFocus(AlertDialog d, Button safe) {
        if (safe != null) d.setOnShowListener(dlg -> safe.requestFocus());
    }
}
