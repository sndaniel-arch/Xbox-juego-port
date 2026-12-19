package com.rexauto.port;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import java.lang.ref.WeakReference;
import java.util.List;

/**
 * Hidden settings, reachable only from the in-game menu (the gear on the
 * virtual gamepad). The launcher home is gone in v1.3 (official-port UX),
 * so graphics, GPU driver, logs and reset live here instead — nothing
 * settings-like shows on the way into the game.
 *
 * Moved verbatim from SetupActivity (v1.2) except for the Activity parameter:
 * these are static so any activity can open them. Changes apply on the next
 * launch (the runtime reads settings.txt once, at startup).
 */
public final class GraphicsDialog {
    static volatile boolean sDriverPickerOpen;
    private static WeakReference<Activity> sDriverPickerOwner;
    public static boolean isDriverPickerOpen() {
        Activity a = sDriverPickerOwner == null ? null : sDriverPickerOwner.get();
        if (sDriverPickerOpen && (a == null || a.isDestroyed())) {
            sDriverPickerOpen = false; sDriverPickerOwner = null; sDriverPickerOwner = null;
        }
        return sDriverPickerOpen;
    }
    /** Request code for the driver-zip picker; MainActivity forwards it here. */
    public static final int REQ_PICK_DRIVER = 3;

    private GraphicsDialog() {
    }

    // (Hunt v1.4.6 ronda 4, A4-R4-09.) One live instance per dialog, same
    // pattern as PadSettingsDialog: the dialog object is the guard, so a
    // destroy-without-dismiss cannot stick a boolean (see there). The
    // graphics, driver and restart dialogs are different dialogs and may
    // stack over each other by design (restart follows graphics OK); each
    // is only guarded against a duplicate of itself.
    private static AlertDialog sDialog;
    private static WeakReference<Activity> sDialogActivity;
    private static AlertDialog sDriverDialog;
    private static WeakReference<Activity> sDriverActivity;
    private static AlertDialog sRestartDialog;
    private static final java.util.concurrent.atomic.AtomicBoolean sDriverImporting =
            new java.util.concurrent.atomic.AtomicBoolean(false);
    public static boolean isDriverImportRunning() { return sDriverImporting.get(); }
    private static WeakReference<Activity> sRestartActivity;

    public static boolean isShowing() {
        return sDriverImporting.get() // R32 progress modal counts
                || isShowing(sDialog, sDialogActivity)
                || isShowing(sDriverDialog, sDriverActivity)
                || isShowing(sRestartDialog, sRestartActivity);
    }

    private static boolean isShowing(AlertDialog dialog, WeakReference<Activity> ref) {
        Activity activity = ref == null ? null : ref.get();
        return dialog != null && dialog.isShowing()
                && activity != null && !activity.isFinishing() && !activity.isDestroyed();
    }

    private static void trackGraphicsDialog(Activity activity, AlertDialog dialog) {
        sDialog = dialog;
        sDialogActivity = new WeakReference<>(activity);
        dialog.setOnDismissListener(d -> {
            if (sDialog == dialog) { sDialog = null; sDialogActivity = null; }
        });
    }

    private static void trackDriverDialog(Activity activity, AlertDialog dialog) {
        sDriverDialog = dialog;
        sDriverActivity = new WeakReference<>(activity);
        dialog.setOnDismissListener(d -> {
            if (sDriverDialog == dialog) { sDriverDialog = null; sDriverActivity = null; }
        });
    }

    private static void trackRestartDialog(Activity activity, AlertDialog dialog) {
        sRestartDialog = dialog;
        sRestartActivity = new WeakReference<>(activity);
        dialog.setOnDismissListener(d -> {
            if (sRestartDialog == dialog) { sRestartDialog = null; sRestartActivity = null; }
        });
    }

    public static void show(Activity activity) {
        // (Hunt v1.4.6 ronda 4, A4-R4-09.) Refuse a duplicate while one is up.
        if (isShowing(sDialog, sDialogActivity)) return;
        // (Caza ronda 6, A4-R6-07.) Sin este guard, un show() sobre una
        // activity terminada/destruida tira WindowManager$BadTokenException;
        // mismo guard que showRestartDialog ya usa.
        if (activity.isFinishing() || activity.isDestroyed()) return;
        GraphicsSettings gs = new GraphicsSettings(activity);
        float dp = activity.getResources().getDisplayMetrics().density;
        int pad = (int) (16 * dp);
        LinearLayout box = new LinearLayout(activity);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(pad, pad, pad, pad);

        label(activity, box, R.string.gfx_preset);
        Spinner preset = new Spinner(activity);
        String[] presets = {"performance", "balanced", "accuracy"};
        java.util.List<String> presetLabels = new java.util.ArrayList<>(java.util.Arrays.asList(
                activity.getString(R.string.preset_performance), activity.getString(R.string.preset_balanced), activity.getString(R.string.preset_accuracy)));
        preset.setAdapter(new ArrayAdapter<>(activity, android.R.layout.simple_spinner_dropdown_item, presetLabels));
        // (Hunt v1.4.6 ronda 3, A4-R3-12.) If the stored value matches no
        // offered option, the spinner sits at position 0 and the OK handler
        // below must NOT write that first option back over the stored
        // value. The *_known flags record whether the stored value was
        // offered; an unknown stored value is only overwritten when the
        // user actually picks a different position.
        final boolean[] presetKnown = {false};
        for (int i = 0; i < presets.length; i++) if (presets[i].equals(gs.presetRaw())) { preset.setSelection(i); presetKnown[0] = true; } // R42 raw
        if (!presetKnown[0]) { presetLabels.add("(actual)"); ((ArrayAdapter<?>) preset.getAdapter()).notifyDataSetChanged(); preset.setSelection(presets.length); } // R30
        box.addView(preset);

        label(activity, box, R.string.gfx_fps_cap);
        Spinner fps = new Spinner(activity);
        int[] caps = {0, 30};
        java.util.List<String> fpsLabels = new java.util.ArrayList<>(java.util.Arrays.asList(
                activity.getString(R.string.fps_off), activity.getString(R.string.fps_30)));
        fps.setAdapter(new ArrayAdapter<>(activity, android.R.layout.simple_spinner_dropdown_item, fpsLabels));
        final boolean[] fpsKnown = {false};
        for (int i = 0; i < caps.length; i++) if (caps[i] == gs.fpsCapRaw()) { fps.setSelection(i); fpsKnown[0] = true; } // R42 raw
        if (!fpsKnown[0]) { fpsLabels.add("(actual)"); ((ArrayAdapter<?>) fps.getAdapter()).notifyDataSetChanged(); fps.setSelection(caps.length); }
        box.addView(fps);

        label(activity, box, R.string.gfx_scale);
        Spinner scale = new Spinner(activity);
        scale.setAdapter(new ArrayAdapter<>(activity, android.R.layout.simple_spinner_dropdown_item,
                activity.getResources().getStringArray(R.array.gfx_scale_options)));
        scale.setSelection(gs.resolutionScale() - 1);
        box.addView(scale);
        // (Ronda 5, C-R5-01.) Warn under the spinner when 2x/3x is
        // picked: on Mali without sparse residency the native side
        // reserves 512 MiB x scale^2 (2 GiB at 2x, 4,5 GiB at 3x) and
        // falls back to 1x on its own if it does not fit, so the user
        // should know the choice may silently run at 1x. The text
        // follows the spinner live; at 1x there is no warning to show.
        final TextView scaleWarn = new TextView(activity);
        scaleWarn.setTextSize(12);
        // Ice blue #8CCBEB: the port palette has no yellow/gold anywhere
        // (user rule), so the warning uses ice blue, not amber.
        scaleWarn.setTextColor(0xFF8CCBEB);
        scaleWarn.setPadding(0, 2, 0, 4);
        box.addView(scaleWarn);
        final Runnable updateScaleWarn = new Runnable() {
            @Override
            public void run() {
                String w = GraphicsSettings.resolutionScaleWarningFor(
                        scale.getSelectedItemPosition() + 1);
                scaleWarn.setText(w == null ? "" : w);
                scaleWarn.setVisibility(w == null ? View.GONE : View.VISIBLE);
            }
        };
        updateScaleWarn.run();
        scale.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int position, long id) {
                updateScaleWarn.run();
            }
            @Override
            public void onNothingSelected(AdapterView<?> parent) {
            }
        });

        label(activity, box, R.string.gfx_video_mode);
        Spinner mode = new Spinner(activity);
        int[][] modes = {{1280, 720}, {1920, 1080}, {1024, 576}, {960, 540}};
        java.util.List<String> modeLabels = new java.util.ArrayList<>(java.util.Arrays.asList(
                activity.getResources().getStringArray(R.array.gfx_mode_options)));
        mode.setAdapter(new ArrayAdapter<>(activity, android.R.layout.simple_spinner_dropdown_item, modeLabels));
        final boolean[] modeKnown = {false};
        // (A4-R3-12.) Match on width AND height: the old width-only match
        // showed e.g. 1280x800 as 1280x720 and OK then overwrote the
        // height as well.
        for (int i = 0; i < modes.length; i++) if (modes[i][0] == gs.videoWidth() && modes[i][1] == gs.videoHeight()) { mode.setSelection(i); modeKnown[0] = true; }
        if (!modeKnown[0]) { modeLabels.add("(actual)"); ((ArrayAdapter<?>) mode.getAdapter()).notifyDataSetChanged(); mode.setSelection(modes.length); }
        box.addView(mode);


        CheckBox vsync = new CheckBox(activity);
        vsync.setText(R.string.gfx_vsync);
        vsync.setChecked(gs.vsync());
        box.addView(vsync);
        final TextView vsyncNote = new TextView(activity);
        vsyncNote.setText(R.string.gfx_vsync_locked);
        vsyncNote.setTextSize(12); vsyncNote.setTextColor(0xFF8CCBEB);
        box.addView(vsyncNote);
        final boolean[] vsyncBeforeLock = {gs.vsync()};
        final boolean[] vsyncWasLocked = {false};
        final Runnable updateVsyncLock = () -> {
            boolean locked = fps.getSelectedItemPosition() < caps.length && caps[fps.getSelectedItemPosition()] > 0;
            if (locked && !vsyncWasLocked[0]) vsyncBeforeLock[0] = vsync.isChecked();
            if (!locked && vsyncWasLocked[0]) vsync.setChecked(vsyncBeforeLock[0]);
            vsyncWasLocked[0] = locked;
            vsync.setEnabled(!locked);
            if (locked) vsync.setChecked(true);
            vsyncNote.setVisibility(locked ? View.VISIBLE : View.GONE);
        };
        fps.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(AdapterView<?> a, View v, int pos, long id) {
                updateVsyncLock.run();
            }
            @Override public void onNothingSelected(AdapterView<?> a) { }
        });
        updateVsyncLock.run();

        CheckBox letterbox = new CheckBox(activity);
        letterbox.setText(R.string.gfx_letterbox);
        letterbox.setChecked(gs.letterbox());
        box.addView(letterbox);

        // No "modo tolerante" toggle: its only effect was emitting
        // env.REX_HEAL_DISCOVER, whose reader (generated dispatcher)
        // is not in this repo -- an unverifiable placebo switch.
        // GraphicsSettings keeps emitting it by default internally.

        CheckBox experimentalDriver = new CheckBox(activity);
        experimentalDriver.setText(R.string.gpu_driver_experimental);
        experimentalDriver.setChecked(gs.experimentalGpuDriver());
        box.addView(experimentalDriver);

        label(activity, box, R.string.gfx_language);
        Spinner language = new Spinner(activity);
        String[] languages = {"es", "en", "fr", "de", "it", "pt", "ja", "ru"};
        // R12: index 0 = Automatico (sistema); manual entries shifted +1.
        java.util.List<String> langLabels = new java.util.ArrayList<>(java.util.Arrays.asList(
                activity.getString(R.string.lang_auto), activity.getString(R.string.lang_es), activity.getString(R.string.lang_en), "Français", "Deutsch", "Italiano", "Português (Brasil)", "日本語", "Русский"));
        language.setAdapter(new ArrayAdapter<>(activity, android.R.layout.simple_spinner_dropdown_item, langLabels));
        final boolean[] languageKnown = {gs.languageAuto()};
        if (gs.languageAuto()) language.setSelection(0);
        else for (int i = 0; i < languages.length; i++) if (languages[i].equals(gs.rawLanguage())) { language.setSelection(i + 1); languageKnown[0] = true; }
        if (!languageKnown[0]) { langLabels.add("(actual)"); ((ArrayAdapter<?>) language.getAdapter()).notifyDataSetChanged(); language.setSelection(languages.length + 1); }
        box.addView(language);

        label(activity, box, R.string.gfx_extra);
        EditText extra = new EditText(activity);
        extra.setHint("clave=valor");
        extra.setText(gs.extra());
        extra.setMinLines(2);
        extra.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                | android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        extra.setTypeface(android.graphics.Typeface.MONOSPACE);
        box.addView(extra);

        // R15: explicit touch/key on a spinner marks it chosen, so
        // picking position 0 over an unknown stored value works.
        final boolean[] presetTouched={false}, fpsTouched={false},
                modeTouched={false}, languageTouched={false};
        Spinner[] touchedSpinners={preset,fps,mode,language};
        boolean[][] touchedFlags={presetTouched,fpsTouched,modeTouched,languageTouched};
        // R18: opening a spinner and cancelling is not choosing.
        // Mark touched only on an effective selection change.
        for (int i=0;i<touchedSpinners.length;i++) {
            final boolean[] flag=touchedFlags[i];
            final Spinner sp=touchedSpinners[i];
            final int initial=sp.getSelectedItemPosition();
            sp.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
                public void onItemSelected(android.widget.AdapterView<?> p, android.view.View v, int pos, long id) {
                    if (pos != initial) flag[0]=true;
                    if (sp == fps) updateVsyncLock.run();
                }
                public void onNothingSelected(android.widget.AdapterView<?> p) { }
            });
        }
        final String cvarsBefore = gs.asCvars().toString();
        ScrollView sv = new ScrollView(activity);
        sv.addView(box);
        AlertDialog dialog = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setTitle(R.string.graphics)
                .setView(sv)
                .setPositiveButton(android.R.string.ok, null)
                .setNegativeButton(android.R.string.cancel, null)
                .create();
        trackGraphicsDialog(activity, dialog);
        dialog.setOnShowListener(d -> { android.widget.Button neg0 = dialog.getButton(AlertDialog.BUTTON_NEGATIVE); if (neg0 != null) neg0.requestFocus(); dialog.getButton(AlertDialog.BUTTON_POSITIVE)
                .setOnClickListener(v -> {
                    String extraText = extra.getText().toString();
                    java.util.List<String> bad = GraphicsSettings.extraInvalidLines(extraText);
                    if (!bad.isEmpty()) {
                        Toast.makeText(activity, activity.getString(
                                R.string.gfx_extra_invalid, String.join(", ", bad)),
                                Toast.LENGTH_LONG).show();
                        return;
                    }
                    java.util.List<String> over = GraphicsSettings.extraOverrideLines(extraText);
                    Runnable apply = () -> {
                        // R18: check driver import BEFORE committing
                        // prefs, so Cancel cannot apply them anyway.
                        if (!experimentalDriver.isChecked() && isDriverImportRunning()) {
                            Toast.makeText(activity, R.string.op_running, Toast.LENGTH_LONG).show();
                            return;
                        }
                        String driverBefore = null;
                        try { driverBefore = new GpuDriver(activity).selected(); } catch (Exception ignored) { }
                        final String driverBeforeF = driverBefore;
                        boolean committed = gs.saveAll(
                                ((presetKnown[0] || presetTouched[0]) && preset.getSelectedItemPosition() < presets.length)
                                        ? presets[preset.getSelectedItemPosition()] : null,
                                ((fpsKnown[0] || fpsTouched[0]) && fps.getSelectedItemPosition() < caps.length)
                                        ? caps[fps.getSelectedItemPosition()] : -1,
                                scale.getSelectedItemPosition() + 1,
                                ((modeKnown[0] || modeTouched[0]) && mode.getSelectedItemPosition() < modes.length)
                                        ? modes[mode.getSelectedItemPosition()][0] + "x"
                                                + modes[mode.getSelectedItemPosition()][1] : null,
"landscape",
                                vsyncWasLocked[0] ? vsyncBeforeLock[0] : vsync.isChecked(), letterbox.isChecked(),
                                experimentalDriver.isChecked(),
                                ((languageKnown[0] || languageTouched[0]) && language.getSelectedItemPosition() <= languages.length)
                                        ? (language.getSelectedItemPosition() == 0 ? null
                                                : languages[language.getSelectedItemPosition() - 1]) : null,
                                ((languageKnown[0] || languageTouched[0]) && language.getSelectedItemPosition() <= languages.length)
                                        ? language.getSelectedItemPosition() == 0 : null,
                                extraText);
                        if (committed && !experimentalDriver.isChecked()) {
                            try { new GpuDriver(activity).select(null); }
                            catch (Exception e) {
                                // R15: selection still active; do not
                                // close or offer restart as success.
                                Toast.makeText(activity, R.string.err_generic,
                                        Toast.LENGTH_LONG).show();
                                return;
                            }
                        }
                        if (!committed) {
                            Toast.makeText(activity, R.string.err_generic,
                                    Toast.LENGTH_LONG).show();
                            return;
                        }
                        dialog.dismiss();
                        try {
                            gs.write(activity);
                            // R16: orientation/experimental-only changes
                            // also offer restart in game.
                            boolean changed = !cvarsBefore.equals(gs.asCvars().toString())
                                    || (!experimentalDriver.isChecked() && driverBeforeF != null);
                            if (activity instanceof MainActivity && changed) showRestartDialog(activity);
                            else Toast.makeText(activity, R.string.gfx_saved,
                                    Toast.LENGTH_LONG).show();
                        } catch (Exception e) {
                            // Prefs already saved: next launch regenerates
                            // settings.txt from them, so say exactly that.
                            Toast.makeText(activity, R.string.gfx_saved_apply_restart,
                                    Toast.LENGTH_LONG).show();
                        }
                    };
                    if (!over.isEmpty()) {
                        AlertDialog overDlg = DialogPad.builder(activity, R.style.AppDialogTheme)
                                .setMessage(activity.getString(R.string.gfx_extra_override,
                                        String.join("\n", over)))
                                .setPositiveButton(android.R.string.ok, (dd, ww) -> apply.run())
                                .setNegativeButton(android.R.string.cancel, null)
                                .create();
                        overDlg.setOnShowListener(x -> {
                            android.widget.Button pos = overDlg.getButton(AlertDialog.BUTTON_POSITIVE);
                            pos.setEnabled(false); pos.postDelayed(() -> pos.setEnabled(true), 900);
                            overDlg.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus();
                        });
                        overDlg.show();
                    } else apply.run();
                }); });
        dialog.show();
    }

    /** After a successful write, offer the restart the settings need. */
    private static void showRestartDialog(Activity activity) {
        if (activity.isFinishing() || activity.isDestroyed()) return;
        // (Hunt v1.4.6 ronda 4, A4-R4-09.) A double-tap on OK ran the
        // handler twice and stacked two restart offers.
        if (isShowing(sRestartDialog, sRestartActivity)) return;
        AlertDialog dialog = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setMessage(activity.getString(R.string.gfx_restart_required) + "\n"
                        + activity.getString(R.string.exit_confirm_msg))
                .setPositiveButton(R.string.gfx_restart_later, null)
                .setNegativeButton(R.string.gfx_restart_now, (d, w) -> restartGame(activity))
                .create();
        DialogPad.markSafeButton(dialog, AlertDialog.BUTTON_POSITIVE); // R29
        trackRestartDialog(activity, dialog);
        dialog.setOnShowListener(d -> {
            // R5 anti double-tap: OK was positive/right; a second tap
            // in the same spot must land on "Mas tarde", and restart
            // stays disabled briefly on the opposite side.
            android.widget.Button neg = dialog.getButton(AlertDialog.BUTTON_NEGATIVE);
            neg.setEnabled(false);
            neg.postDelayed(() -> neg.setEnabled(true), 900);
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).requestFocus();
        });
        dialog.show();
    }

    /**
     * Restart the game so the new settings.txt takes effect. The native
     * runtime (SDL thread + guest threads) lives in this process, so
     * finishing the activity alone would leave it running: queue the fresh
     * MainActivity with the system first, then exit this process. The
     * queued launch survives the exit (ActivityManager holds the intent),
     * so the game comes back in a fresh process; SetupActivity routes
     * straight back into MainActivity because the game root is valid.
     * Phone verification required: this path has no CI coverage.
     */
    private static void restartGame(Activity activity) {
        Intent i = new Intent(activity, MainActivity.class);
        i.putExtra("play", true);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        activity.startActivity(i);
        activity.finish();
        System.exit(0);
    }

    private static void label(Activity activity, LinearLayout parent, int text) {
        TextView t = new TextView(activity);
        t.setText(text);
        t.setTextSize(13);
        t.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        t.setTextColor(0xFFDCE8F5);
        t.setPadding(0, 12, 0, 4);
        parent.addView(t);
    }

    // --- custom GPU driver (Turnip on Adreno, PanVK on Mali) ----------------

    public static void showDriverDialog(Activity activity) {
        if (isDriverImportRunning()) {
            Toast.makeText(activity, R.string.op_running, Toast.LENGTH_LONG).show(); return;
        }
        // (Hunt v1.4.6 ronda 4, A4-R4-09.) Refuse a duplicate while one is up.
        if (isShowing(sDriverDialog, sDriverActivity)) return;
        // (Caza ronda 6, A4-R6-07.) Igual que en show(): no mostrar nada
        // sobre una activity terminada/destruida (BadTokenException).
        if (activity.isFinishing() || activity.isDestroyed()) return;
        // Experimental gate (user rule: risky core changes behind a switch).
        // The switch lives in the graphics dialog; offer to turn it on here.
        GraphicsSettings gs = new GraphicsSettings(activity);
        if (!gs.experimentalGpuDriver()) {
            AlertDialog prompt = DialogPad.builder(activity, R.style.AppDialogTheme)
                    .setTitle(R.string.gpu_driver)
                    .setMessage(R.string.gpu_driver_experimental_off)
                    .setPositiveButton(R.string.gpu_driver_experimental_enable, (dd, ww) -> {
                        gs.setExperimentalGpuDriver(true);
                        // The prompt is still showing when this listener
                        // runs (AlertDialog dismisses after the listener):
                        // clear its guard entry first, or the recursive
                        // call below would see it and refuse to open.
                        sDriverDialog = null;
                        sDriverActivity = null;
                        showDriverDialog(activity);
                    })
                    .setNegativeButton(android.R.string.cancel, null)
                    .create();
            // (Caza ronda 6, A4-R6-07.) Guard antes de mostrar el prompt
            // de experimental-off (misma familia que el de la entrada).
            if (activity.isFinishing() || activity.isDestroyed()) return;
            trackDriverDialog(activity, prompt);
            prompt.show();
            return;
        }
        GpuDriver gd = new GpuDriver(activity);
        List<GpuDriver.Info> list = gd.installed();
        String[] names = new String[list.size() + 1];
        names[0] = activity.getString(R.string.gpu_driver_system);
        int checked = 0;
        for (int i = 0; i < list.size(); i++) {
            GpuDriver.Info d = list.get(i);
            names[i + 1] = d.name + (d.version.isEmpty() ? "" : "  (" + d.version + ")");
            if (d.slug.equals(gd.selected())) checked = i + 1;
        }
        final int[] pick = {checked};
        final boolean[] driverTouched = {false}; // R41
        final int checked0 = checked; // R32
        String note = null;
        String selectedSlug0 = gd.selected();
        if (selectedSlug0 != null && checked == 0)
            note = activity.getString(R.string.gpu_driver_missing_selection, selectedSlug0);
        else if (!GpuDriver.supportsCustomDriver())
            note = activity.getString(R.string.gpu_driver_not_supported);
        else if (GpuDriver.isMali())
            note = activity.getString(R.string.gpu_driver_mali_note);
        if (!list.isEmpty()) note = (note == null ? "" : note + "\n")
                + activity.getString(R.string.gpu_driver_remove_hint);
        float dp2 = activity.getResources().getDisplayMetrics().density;
        android.widget.LinearLayout driverBox = new android.widget.LinearLayout(activity);
        driverBox.setOrientation(android.widget.LinearLayout.VERTICAL);
        int dpad = (int) (20 * dp2); driverBox.setPadding(dpad, dpad, dpad, 0);
        android.widget.TextView noteView = new android.widget.TextView(activity);
        noteView.setText(note); noteView.setTextSize(14);
        noteView.setTextColor(0xFFDCE8F5);
        if (note != null && !note.isEmpty()) driverBox.addView(noteView); // R40 no empty gap
        android.widget.Button[] removeBtnHolder = new android.widget.Button[1];
        android.widget.ListView driverList = new android.widget.ListView(activity);
        driverList.setChoiceMode(android.widget.ListView.CHOICE_MODE_SINGLE);
        driverList.setAdapter(new ArrayAdapter<>(activity,
                android.R.layout.simple_list_item_single_choice, names));
        driverList.setItemChecked(checked, true);
        driverList.setOnItemClickListener((parent, view, w, id) -> { pick[0] = w; driverTouched[0] = true; if (removeBtnHolder[0] != null) removeBtnHolder[0].setEnabled(w != 0); });
        driverBox.addView(driverList, new android.widget.LinearLayout.LayoutParams(-1, 0, 1f));
        if (checked >= 0) driverList.setSelection(checked);
        android.widget.Button removeDriverBtn = new android.widget.Button(activity);
        removeDriverBtn.setText(R.string.gpu_driver_remove_selected);
        removeDriverBtn.setAllCaps(false);
        removeDriverBtn.setEnabled(pick[0] != 0); removeBtnHolder[0] = removeDriverBtn; // R40 no placebo
        if (!list.isEmpty()) driverBox.addView(removeDriverBtn);
        AlertDialog.Builder b = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setTitle(R.string.gpu_driver)
                .setView(driverBox)
                .setPositiveButton(android.R.string.ok, null)
                .setNeutralButton(R.string.gpu_driver_import, (d, w) -> {
                    Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                    i.addCategory(Intent.CATEGORY_OPENABLE);
                    i.setType("*/*");
                    i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/zip", "application/x-zip-compressed", "application/octet-stream"});
                    sDriverPickerOpen = true; sDriverPickerOwner = new WeakReference<>(activity);
                    try { activity.startActivityForResult(i, REQ_PICK_DRIVER); }
                    catch (Throwable e) { sDriverPickerOpen = false; sDriverPickerOwner = null;
                        Toast.makeText(activity, R.string.err_no_picker, Toast.LENGTH_LONG).show();
                    }
                })
                .setNegativeButton(android.R.string.cancel, null);
        AlertDialog dlg = b.create();
        // getListView() is null until the dialog is shown (the ListView is
        // created in onCreate): show first, then attach the listener.
        // (Caza ronda 6, A4-R6-07.) Guard antes de dlg.show(), como en la
        // entrada de este metodo.
        if (activity.isFinishing() || activity.isDestroyed()) return;
        trackDriverDialog(activity, dlg);
        dlg.show();
        dlg.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            if (isDriverImportRunning()) {
                Toast.makeText(activity, R.string.op_running, Toast.LENGTH_LONG).show(); return;
            }
            try {
                if (pick[0] != 0 && !GpuDriver.supportsCustomDriver()) {
                    Toast.makeText(activity, R.string.gpu_driver_unsupported, Toast.LENGTH_LONG).show();
                    return; // R15: keep list open
                }
                String before = gd.selected();
                // R32: OK with missing selection untouched keeps it.
                if (pick[0] == 0 && before != null && checked0 == 0 && !driverTouched[0]) { dlg.dismiss(); return; }
                String after = pick[0] == 0 ? null : list.get(pick[0] - 1).slug;
                gd.select(after);
                Toast.makeText(activity, pick[0] == 0
                        ? activity.getString(R.string.gpu_driver_system)
                        : activity.getString(R.string.gpu_driver_next_launch, list.get(pick[0] - 1).name),
                        Toast.LENGTH_LONG).show();
                dlg.dismiss();
                if (activity instanceof MainActivity
                        && (before == null ? after != null : !before.equals(after)))
                    showRestartDialog(activity);
            } catch (Exception e) { Toast.makeText(activity, e.toString(), Toast.LENGTH_LONG).show(); }
        });
        if (!GpuDriver.supportsCustomDriver())
            dlg.getButton(AlertDialog.BUTTON_NEUTRAL).setEnabled(false);
        driverList.setOnItemLongClickListener((p, v, pos, id) -> {
            if (pos == 0) return true;
            // (Caza ronda 7, A4-R7-03.) Same guard as show() (A4-R6-07):
            // the long-click fires from a live dialog, but the activity
            // can have died under it; no show() on a finishing/destroyed
            // activity (WindowManager$BadTokenException).
            if (activity.isFinishing() || activity.isDestroyed()) return true;
            confirmRemoveDriver(activity, gd, dlg, list.get(pos - 1));
            return true;
        });
        removeDriverBtn.setOnClickListener(v -> {
            if (pick[0] == 0) {
                Toast.makeText(activity, R.string.gpu_driver_system, Toast.LENGTH_SHORT).show();
                return;
            }
            confirmRemoveDriver(activity, gd, dlg, list.get(pick[0] - 1));
        });
    }


    /** R12: driver removal = destructive, double confirmation. */
    private static void confirmRemoveDriver(Activity activity, GpuDriver gd,
            AlertDialog dlg, GpuDriver.Info d) {
        if (activity.isFinishing() || activity.isDestroyed()) return;
        AlertDialog first = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setMessage(activity.getString(R.string.gpu_driver_remove, d.name))
                .setPositiveButton(R.string.continue_label, (dd, ww) -> {
                    AlertDialog second = DialogPad.builder(activity, R.style.AppDialogTheme)
                            .setMessage(activity.getString(R.string.gpu_driver_remove_confirm2, d.name))
                            .setPositiveButton(android.R.string.cancel, null)
                            .setNegativeButton(R.string.remove_yes, (d2, w2) -> {
                                if (isDriverImportRunning()) {
                                    Toast.makeText(activity, R.string.op_running, Toast.LENGTH_LONG).show(); return;
                                }
                                boolean ok = true;
                                boolean wasSelected = d.slug.equals(gd.selected());
                                try { gd.remove(d.slug); }
                                catch (Exception e) { ok = false; Toast.makeText(activity, e.toString(), Toast.LENGTH_LONG).show(); }
                                if (!ok) return;
                                dlg.dismiss();
                                if (sDriverDialog == dlg) { sDriverDialog = null; sDriverActivity = null; } // R32 reopen
                                if (activity instanceof MainActivity && wasSelected) showRestartDialog(activity);
                                else if (!(activity instanceof MainActivity)) showDriverDialog(activity);
                            }).create();
                    DialogPad.markSafeButton(second, AlertDialog.BUTTON_POSITIVE); // R29
                    second.setOnShowListener(x -> {
                        android.widget.Button neg = second.getButton(AlertDialog.BUTTON_NEGATIVE);
                        neg.setEnabled(false); neg.postDelayed(() -> neg.setEnabled(true), 900);
                        second.getButton(AlertDialog.BUTTON_POSITIVE).requestFocus();
                    });
                    second.show();
                })
                .setNegativeButton(android.R.string.cancel, null).create();
        first.setOnShowListener(x -> first.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus());
        first.show();
    }

    /** Called by the host activity's onActivityResult for REQ_PICK_DRIVER. */
    public static void onDriverPickerClosed() { sDriverPickerOpen = false; sDriverPickerOwner = null; }
    public static void onDriverPicked(Activity activity, Intent data) {
        sDriverPickerOpen = false; sDriverPickerOwner = null;
        if (data == null || data.getData() == null) return;
        if (activity.isFinishing() || activity.isDestroyed()) return;
        // Trust gate before any native code is installed/selected.
        AlertDialog trust = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setTitle(R.string.gpu_driver_trust_title)
                .setMessage(R.string.gpu_driver_trust_msg)
                .setPositiveButton(R.string.gpu_driver_import_yes,
                        (d, w) -> importDriver(activity, data.getData()))
                .setNegativeButton(android.R.string.cancel, null)
                .create();
        trackDriverDialog(activity, trust);
        trust.setOnShowListener(d -> {
            android.widget.Button pos = trust.getButton(AlertDialog.BUTTON_POSITIVE);
            pos.setEnabled(false);
            pos.postDelayed(() -> pos.setEnabled(true), 900);
            trust.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus();
        });
        trust.show();
    }

    private static void importDriver(Activity activity, Uri uri) {
        if (!sDriverImporting.compareAndSet(false, true)) return;
        final java.util.concurrent.atomic.AtomicBoolean cancel =
                new java.util.concurrent.atomic.AtomicBoolean(false);
        final android.os.CancellationSignal signal = new android.os.CancellationSignal();
        final AlertDialog[] progress = {null};
        try {
            progress[0] = DialogPad.builder(activity, R.style.AppDialogTheme)
                    .setMessage(R.string.op_running)
                    .setCancelable(false)
                    .setNegativeButton(R.string.cancel_import, null).create();
            DialogPad.applyBToNegative(progress[0]); // R25 B=cancel import
            progress[0].show();
            // R17: AlertDialog button auto-dismisses; intercept so the
            // import keeps visible progress while cancelling.
            progress[0].getButton(AlertDialog.BUTTON_NEGATIVE).setOnClickListener(v -> {
                cancel.set(true); signal.cancel();
                progress[0].setMessage(activity.getString(R.string.cancelling));
                v.setEnabled(false);
            });
        } catch (Throwable e) { // R32 never import mute without UI
            sDriverImporting.set(false);
            Toast.makeText(activity, R.string.err_generic, Toast.LENGTH_LONG).show();
            return;
        }
        // (Caza ronda 7, A4-R7-04.) The import thread below used to capture
        // the activity (new GpuDriver(activity), activity.getContent-
        // Resolver(), activity.runOnUiThread(...)), so a destroyed
        // activity was retained until the driver zip finished importing.
        // The thread now holds only a WeakReference to the activity plus
        // the application context (all the import needs: prefs, files
        // dir, ContentResolver). The completion callback posts on the
        // static main looper and dereferences the weak reference there,
        // keeping the R8-F2 liveness guard: if the activity died mid-
        // import there is no Toast to show and no dialog to reopen, and
        // the driver is installed all the same (importZip + select
        // already ran on the application context).
        final WeakReference<Activity> selfRef = new WeakReference<>(activity);
        final Context appCtx = activity.getApplicationContext();
        final ContentResolver appResolver = appCtx.getContentResolver();
        Thread _thr_import_driver = new Thread(() -> {
            try {
                GpuDriver gd = new GpuDriver(appCtx);
                // (Ronda 6, auditor F — R6-F7.) getLastPathSegment() puede
                // devolver null (content:// sin segmento): el null llegaba
                // a importZip como displayName y a los mensajes como "null".
                String name = uri.getLastPathSegment();
                if (name == null) name = "driver.zip";
                GpuDriver.Info info = gd.importZip(appResolver, uri, name, cancel::get, signal);
                // R16/R33: cancel at tail: installed but not selected, say so.
                if (cancel.get()) {
                    new Handler(Looper.getMainLooper()).post(() -> {
                        sDriverImporting.set(false);
                        if (progress[0] != null) try { progress[0].dismiss(); } catch (Throwable ignored) { }
                        Activity a = selfRef.get();
                        if (a == null || a.isFinishing() || a.isDestroyed()) return;
                        boolean stillSelected = info.slug.equals(new GpuDriver(a).selected()); // R42
                        Toast.makeText(a, stillSelected
                                ? a.getString(R.string.gpu_driver_installed, info.name)
                                : a.getString(R.string.gpu_driver_installed_not_selected, info.name), Toast.LENGTH_LONG).show();
                        if (!(a instanceof MainActivity)) showDriverDialog(a);
                    });
                    return;
                }
                gd.select(info.slug);
                new Handler(Looper.getMainLooper()).post(() -> {
                    sDriverImporting.set(false);
                    if (progress[0] != null) try { progress[0].dismiss(); } catch (Throwable ignored) { }
                    Activity a = selfRef.get();
                    // (Ronda 8, auditor F - R8-F2.) El import corre en un
                    // hilo: si la actividad murio antes de que el callback
                    // llegara (el usuario salio de la app a mitad del
                    // import), mostrar un Toast o un dialogo con su
                    // contexto tira WindowManager$BadTokenException y
                    // crashea el hilo principal. Sin dialogo que reabrir
                    // ni toast que mostrar: el driver quedo instalado
                    // igual (importZip + select ya corrieron).
                    if (a == null || a.isFinishing() || a.isDestroyed()) return;
                    Toast.makeText(a, a.getString(R.string.gpu_driver_installed, info.name), Toast.LENGTH_LONG).show();
                    if (a instanceof MainActivity) showRestartDialog(a);
                    else showDriverDialog(a);
                });
            } catch (Throwable e) {
                new Handler(Looper.getMainLooper()).post(() -> {
                    sDriverImporting.set(false);
                    if (progress[0] != null) try { progress[0].dismiss(); } catch (Throwable ignored) { }
                    Activity a = selfRef.get();
                    if (a == null || a.isFinishing() || a.isDestroyed()) return;
                    Toast.makeText(a, cancel.get() ? a.getString(R.string.import_cancelled)
                            : e.getMessage() == null ? a.getString(R.string.err_generic) : e.getMessage(), Toast.LENGTH_LONG).show();
                    if (!(a instanceof MainActivity)) showDriverDialog(a);
                });
            }
        }, "import-driver"); try { _thr_import_driver.start(); } catch (Throwable e) {
            sDriverImporting.set(false);
            if (progress[0] != null) try { progress[0].dismiss(); } catch (Throwable ignored) { }
            Toast.makeText(activity, R.string.err_generic, Toast.LENGTH_LONG).show(); // R41
        }
    }
}
