package com.rexauto.port.gamepad;

import android.app.Activity;
import android.app.AlertDialog;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CompoundButton;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import com.rexauto.port.GameFiles;
import com.rexauto.port.GpuDriver;
import com.rexauto.port.GraphicsDialog;
import com.rexauto.port.LogsDialog;
import com.rexauto.port.R;

import java.io.File;

/**
 * In-game settings for the virtual gamepad: size, opacity, haptics and a
 * "hide overlay" action. Fully programmatic (no XML layout), dark themed to
 * match the gamepad's glass style, and centered so it stays reachable in
 * landscape. Changes persist immediately via PadSettings; the onChanged
 * callback lets the overlay re-layout while the dialog stays open.
 */
public final class PadSettingsDialog {

    // (Hunt v1.4.6 ronda 4, A4-R4-09.) A fast double-tap on the gear opened
    // two dialogs over the same PadSettings; both wrote on OK and the last
    // one won. One dialog at a time: the live instance is the guard, not a
    // bare boolean — a boolean cleared only by OnDismissListener would stick
    // if the activity is destroyed with the dialog open, since the framework
    // does not fire OnDismissListener then; a stale instance whose activity
    // is gone, or which is no longer showing, is dropped and the dialog can
    // open again.
    private static AlertDialog sDialog;
    private static java.lang.ref.WeakReference<Activity> sDialogActivity;

    /** True when this dialog is currently up in a live activity. */
    public static boolean isShowing() {
        Activity a = sDialogActivity == null ? null : sDialogActivity.get();
        boolean live = sDialog != null && sDialog.isShowing()
                && a != null && !a.isFinishing() && !a.isDestroyed();
        if (!live && (a == null || a.isDestroyed())) { sDialog = null; sDialogActivity = null; } // R29
        return live;
    }

    /** One labeled percent slider bound to a clamped settings value. */
    private static final class SliderRow {
        final TextView label;
        final SeekBar bar;
        final float min;
        final float max;
        final int labelRes;
        final Activity activity;

        SliderRow(Activity activity, float density, int labelRes,
                  float min, float max, float initial,
                  ExtraListener extra) {
            this.activity = activity;
            this.min = min;
            this.max = max;
            this.labelRes = labelRes;

            final LinearLayout box = new LinearLayout(activity);
            box.setOrientation(LinearLayout.VERTICAL);
            box.setPadding(0, (int) (10 * density), 0, 0);

            label = new TextView(activity);
            label.setTextSize(14);
            box.addView(label);

            bar = new SeekBar(activity);
            bar.setMax(100);
            box.addView(bar);

            bar.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
                @Override
                public void onProgressChanged(SeekBar seekBar, int progress,
                                              boolean fromUser) {
                    final float value = fromProgress(progress);
                    label.setText(sizeLabel(value));
                    if (fromUser && extra != null) {
                        extra.onProgress(progress, true);
                    }
                }

                @Override
                public void onStartTrackingTouch(SeekBar seekBar) {
                }

                @Override
                public void onStopTrackingTouch(SeekBar seekBar) {
                }
            });
            setValue(initial);

            view = box;
        }

        final View view;

        /** Honest size label: chosen % plus what fits this screen. */
        String sizeLabel(float value) {
            if (labelRes != R.string.pad_size)
                return activity.getString(labelRes, Math.round(value * 100));
            android.util.DisplayMetrics dm = activity.getResources().getDisplayMetrics();
            float aspect = (float) Math.max(dm.widthPixels, dm.heightPixels)
                    / Math.max(1, Math.min(dm.widthPixels, dm.heightPixels));
            // Portrait orientation option: aspect inverts.
            try {
                if ("portrait".equals(new com.rexauto.port.GraphicsSettings(activity).orientation()))
                    aspect = 1f / aspect;
            } catch (Exception ignored) { }
            float eff = PadGeometry.effectiveScale(aspect, value);
            if (eff < value - 0.005f)
                return activity.getString(R.string.pad_size_capped,
                        Math.round(value * 100), Math.round(eff * 100));
            return activity.getString(labelRes, Math.round(value * 100));
        }

        float fromProgress(int progress) {
            return min + (max - min) * (progress / 100f);
        }

        void setValue(float value) {
            final int progress = Math.round((value - min) / (max - min) * 100f);
            bar.setProgress(progress);
            label.setText(sizeLabel(value));
        }
    }

    /** Single-method hook for the caller's on-change handling. */
    private interface ExtraListener {
        void onProgress(int progress, boolean fromUser);
    }

    interface OnChanged {
        void onPadSettingsChanged();
    }

    private PadSettingsDialog() {
    }

    static void show(Activity activity, PadSettings settings, OnChanged onChanged) {
        show(activity, settings, onChanged, false);
    }
    static void show(Activity activity, PadSettings settings, OnChanged onChanged,
            boolean fromLauncher) {
        // (Hunt v1.4.6 ronda 4, A4-R4-09.) Refuse a second instance while
        // one is up; VirtualPadView checks isShowing() too, but show() is
        // the choke point.
        if (isShowing()) return;
        // (Caza ronda 6, A4-R6-07.) Sin este guard, un show() sobre una
        // activity terminada/destruida tira WindowManager$BadTokenException;
        // mismo guard que GraphicsDialog.showRestartDialog ya usa.
        if (activity.isFinishing() || activity.isDestroyed()) return;
        final float density = activity.getResources().getDisplayMetrics().density;
        final int pad = (int) (20 * density);

        final LinearLayout root = new LinearLayout(activity);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(pad, pad, pad, pad / 2);

        final TextView title = new TextView(activity);
        title.setText(R.string.pad_settings_title);
        title.setTextSize(18);
        title.setPadding(0, 0, 0, (int) (10 * density));
        root.addView(title);

        final SliderRow size = new SliderRow(activity, density, R.string.pad_size,
                PadSettings.SCALE_MIN, PadSettings.SCALE_MAX, settings.scale(),
                (progress, fromUser) -> {
                    if (fromUser) {
                        settings.setScale(PadSettings.SCALE_MIN
                                + (PadSettings.SCALE_MAX - PadSettings.SCALE_MIN)
                                * (progress / 100f));
                        onChanged.onPadSettingsChanged();
                    }
                });
        root.addView(size.view);
        final TextView sizeNote = new TextView(activity);
        sizeNote.setText(R.string.pad_size_note);
        sizeNote.setTextSize(12);
        root.addView(sizeNote);
        final Switch enabled = new Switch(activity);
        enabled.setText(R.string.pad_enabled);
        enabled.setTextSize(15);
        enabled.setPadding(0, (int) (10 * density), 0, (int) (2 * density));
        enabled.setChecked(settings.enabled());
        enabled.setOnCheckedChangeListener((CompoundButton b, boolean checked) -> {
            settings.setEnabled(checked);
            onChanged.onPadSettingsChanged();
        });
        root.addView(enabled);
        TextView coop = new TextView(activity);
        coop.setText("Cooperativo: Igniculus (J2) necesita un segundo mando físico; el orden J1/J2 depende de qué mando se conecte primero. Tamaño, opacidad y vibración se aplican al instante en el juego; desde el launcher, al abrirlo.");
        coop.setTextSize(13); coop.setPadding(0, (int) (4 * density), 0, (int) (8 * density));
        root.addView(coop);
        final TextView padCount = new TextView(activity);
        padCount.setTextSize(13); padCount.setPadding(0, 0, 0, (int) (8 * density));
        root.addView(padCount);
        Runnable refreshPads = () -> {
            java.util.List<String> names = new java.util.ArrayList<>();
            java.util.Set<String> seen = new java.util.HashSet<>();
            for (int id : android.view.InputDevice.getDeviceIds()) {
                android.view.InputDevice dev = android.view.InputDevice.getDevice(id);
                if (dev == null || dev.isVirtual()) continue;
                int src = dev.getSources();
                if ((src & android.view.InputDevice.SOURCE_GAMEPAD)
                            == android.view.InputDevice.SOURCE_GAMEPAD
                        || (src & android.view.InputDevice.SOURCE_JOYSTICK) != 0) {
                    String key = dev.getDescriptor() != null ? dev.getDescriptor()
                            : dev.getName() + "|" + dev.getVendorId() + "|" + dev.getProductId();
                    if (seen.add(key)) names.add(dev.getName());
                }
            }
            padCount.setText(names.isEmpty()
                    ? "Mandos del sistema detectados: ninguno"
                     : "Mandos del sistema detectados: " + names.size() + " (" + String.join(", ", names) + ")");
        };
        refreshPads.run();
        android.hardware.input.InputManager im = (android.hardware.input.InputManager)
                activity.getSystemService(android.content.Context.INPUT_SERVICE);
        final android.hardware.input.InputManager.InputDeviceListener[] padListenerRef =
                new android.hardware.input.InputManager.InputDeviceListener[1];
        android.hardware.input.InputManager.InputDeviceListener padListener =
                new android.hardware.input.InputManager.InputDeviceListener() {
                    private void alive() { // R29 self-unregister, no activity leak
                        if (activity.isDestroyed()) {
                            if (im != null) im.unregisterInputDeviceListener(padListenerRef[0]);
                        } else refreshPads.run();
                    }
                    public void onInputDeviceAdded(int id) { alive(); }
                    public void onInputDeviceRemoved(int id) { alive(); }
                    public void onInputDeviceChanged(int id) { alive(); }
                };
        padListenerRef[0] = padListener;
        if (im != null) im.registerInputDeviceListener(padListener,
                new android.os.Handler(android.os.Looper.getMainLooper()));

        final SliderRow opacity = new SliderRow(activity, density, R.string.pad_opacity,
                PadSettings.OPACITY_MIN, PadSettings.OPACITY_MAX, settings.opacity(),
                (progress, fromUser) -> {
                    if (fromUser) {
                        settings.setOpacity(PadSettings.OPACITY_MIN
                                + (PadSettings.OPACITY_MAX - PadSettings.OPACITY_MIN)
                                * (progress / 100f));
                        onChanged.onPadSettingsChanged();
                    }
                });
        root.addView(opacity.view);

        final Switch haptics = new Switch(activity);
        haptics.setText(R.string.pad_haptics);
        haptics.setTextSize(15);
        haptics.setPadding(0, (int) (14 * density), 0, (int) (6 * density));
        haptics.setChecked(settings.haptics());
        haptics.setOnCheckedChangeListener((CompoundButton b, boolean checked) -> {
            settings.setHaptics(checked);
            onChanged.onPadSettingsChanged();
        });
        root.addView(haptics);

        final AlertDialog dialog = com.rexauto.port.DialogPad.builder(activity,
                R.style.AppDialogTheme)
                .setView(scrollWrap(activity, root))
                .setCancelable(true)
                .setNegativeButton(R.string.close_label, null) // R15: applies instantly, not a cancel
                .create();

        // Buttons row: reset defaults + hide overlay.
        final LinearLayout buttons = new LinearLayout(activity);
        buttons.setOrientation(LinearLayout.HORIZONTAL);
        buttons.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        final Button hide = new Button(activity);
        final Button reset = new Button(activity);
        reset.setText(R.string.pad_reset);
        reset.setOnClickListener(v -> {
            android.app.AlertDialog first = com.rexauto.port.DialogPad.builder(activity, R.style.AppDialogTheme)
                    .setMessage(R.string.pad_reset_confirm)
                    .setPositiveButton(R.string.continue_label, (dd, ww) -> {
                        android.app.AlertDialog second = com.rexauto.port.DialogPad.builder(activity, R.style.AppDialogTheme)
                                .setMessage(R.string.pad_reset_confirm2)
                                .setPositiveButton(android.R.string.cancel, null)
                                .setNegativeButton(R.string.pad_reset_yes, (d2, w2) -> {
                                    settings.resetToDefaults();
                                    enabled.setChecked(settings.enabled());
                                    haptics.setChecked(settings.haptics());
                                    size.setValue(settings.scale());
                                    opacity.setValue(settings.opacity());
                                    hide.setText(settings.hidden() ? R.string.pad_show : R.string.pad_hide);
                                    onChanged.onPadSettingsChanged();
                                }).create();
                        com.rexauto.port.DialogPad.markSafeButton(second, android.app.AlertDialog.BUTTON_POSITIVE); // R29
                        second.setOnShowListener(x -> {
                            android.widget.Button neg = second.getButton(android.app.AlertDialog.BUTTON_NEGATIVE);
                            neg.setEnabled(false); neg.postDelayed(() -> neg.setEnabled(true), 900);
                            second.getButton(android.app.AlertDialog.BUTTON_POSITIVE).requestFocus();
                        });
                        second.show();
                    })
                    .setNegativeButton(android.R.string.cancel, null).create();
            first.setOnShowListener(x -> first.getButton(android.app.AlertDialog.BUTTON_NEGATIVE).requestFocus());
            first.show();
        });
        buttons.addView(reset, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        hide.setText(settings.hidden() ? R.string.pad_show : R.string.pad_hide);
        hide.setOnClickListener(v -> {
            boolean showing = settings.hidden();
            settings.setHidden(!settings.hidden());
            if (showing) { settings.setEnabled(true); enabled.setChecked(true); }
            dialog.dismiss();
            onChanged.onPadSettingsChanged();
        });
        buttons.addView(hide, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        root.addView(buttons);

        // Hidden settings (v1.3): the launcher home is gone, so graphics,
        // logs, GPU driver and reset live here, inside the game. Nothing
        // settings-like shows on the way into the game.
        final LinearLayout hidden = new LinearLayout(activity);
        hidden.setOrientation(LinearLayout.HORIZONTAL);
        hidden.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        hidden.setPadding(0, (int) (8 * density), 0, 0);

        final Button gfxBtn = new Button(activity);
        gfxBtn.setText(R.string.graphics);
        gfxBtn.setOnClickListener(v -> GraphicsDialog.show(activity));
        hidden.addView(gfxBtn, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        final Button logsBtn = new Button(activity);
        logsBtn.setText(R.string.logs);
        logsBtn.setOnClickListener(v -> LogsDialog.show(activity));
        hidden.addView(logsBtn, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        // R39 (log ZIP, commit separado del Lote 1): exporta el registro
        // completo como ZIP compartible, para que cada prueba de telefono
        // de un lote de el log entero rapido. Solo Java/Android.
        final Button shareLogBtn = new Button(activity);
        shareLogBtn.setText(R.string.log_share_zip);
        shareLogBtn.setOnClickListener(v -> LogsDialog.shareLogZip(activity));
        hidden.addView(shareLogBtn, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        // R18: from launcher, Controles must not duplicate Ajustes;
        // hidden rows only in game (gear), where Ajustes is absent.
        if (!fromLauncher) root.addView(hidden);

        final LinearLayout hidden2 = new LinearLayout(activity);
        hidden2.setOrientation(LinearLayout.HORIZONTAL);
        hidden2.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        hidden2.setPadding(0, (int) (8 * density), 0, 0);

        if (GpuDriver.supportsCustomDriver()) {
            final Button driverBtn = new Button(activity);
            driverBtn.setText(R.string.gpu_driver);
            driverBtn.setOnClickListener(v -> GraphicsDialog.showDriverDialog(activity));
            hidden2.addView(driverBtn, new LinearLayout.LayoutParams(0,
                    ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        }
        if (!fromLauncher) root.addView(hidden2);

        // Center the dialog on landscape screens.
        if (dialog.getWindow() != null) {
            dialog.getWindow().setGravity(Gravity.CENTER);
        }
        // (Hunt v1.4.6 ronda 4, A4-R4-09.) Track the live instance for the
        // isShowing() guard; clear it on dismiss (the == check keeps a
        // newer dialog from being cleared by an older one's dismiss).
        sDialog = dialog;
        sDialogActivity = new java.lang.ref.WeakReference<>(activity);
        dialog.setOnDismissListener(d -> {
            if (im != null) im.unregisterInputDeviceListener(padListener);
            if (sDialog == dialog) {
                sDialog = null;
                sDialogActivity = null;
            }
        });
        dialog.show();
    }

    private static ScrollView scrollWrap(Activity activity, View root) {
        ScrollView sv = new ScrollView(activity);
        sv.addView(root);
        return sv;
    }

    private static boolean deleteRecursively(File f) {
        if (f == null || !f.exists()) return true;
        boolean ok = true;
        if (f.isDirectory()) {
            File[] kids = f.listFiles();
            if (kids != null) for (File k : kids) ok = deleteRecursively(k) && ok;
        }
        return f.delete() && ok;
    }
}
