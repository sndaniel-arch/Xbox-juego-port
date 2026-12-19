package com.rexauto.port;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.widget.Button;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.lang.ref.WeakReference;

/**
 * Log viewer + crash report. Moved verbatim from SetupActivity (v1.2).
 * In v1.3 the launcher home is gone, so the full log viewer lives in the
 * hidden in-game menu (the gear on the virtual gamepad) and the crash report
 * is shown by the first-run router before the game starts — never on the way
 * into the game.
 */
public final class LogsDialog {
    private LogsDialog() {
    }

    // (Hunt v1.4.6 ronda 4, A4-R4-09.) One live instance, same pattern as
    // PadSettingsDialog: the dialog object is the guard, so a
    // destroy-without-dismiss cannot stick a boolean (see there). The
    // crash-report / driver-guard dialogs below are one-shot startup
    // gates, not double-tappable buttons, so they keep their own flow.
    private static AlertDialog sDialog;
    private static AlertDialog sPrivacyDialog;
    // R42: startup gates are modal too; picker continuation and
    // watchdogs must see them through isShowing().
    private static AlertDialog sStartupDialog;
    private static WeakReference<Activity> sStartupActivity;
    private static WeakReference<Activity> sDialogActivity;
    private static WeakReference<Activity> sPrivacyActivity;

    /** R29: privacy-only guard; viewer itself must not block share/copy. */
    private static boolean isPrivacyShowing() {
        Activity pa = sPrivacyActivity == null ? null : sPrivacyActivity.get();
        if (sPrivacyDialog != null && sPrivacyDialog.isShowing()
                && pa != null && !pa.isFinishing() && !pa.isDestroyed()) return true;
        if (sPrivacyDialog != null && (pa == null || pa.isDestroyed())) {
            sPrivacyDialog = null; sPrivacyActivity = null;
        }
        return false;
    }
    /** True when the log viewer is currently up in a live activity. */
    public static boolean isShowing() {
        Activity a = sDialogActivity == null ? null : sDialogActivity.get();
        Activity pa = sPrivacyActivity == null ? null : sPrivacyActivity.get();
        if (sPrivacyDialog != null && sPrivacyDialog.isShowing()
                && pa != null && !pa.isFinishing() && !pa.isDestroyed()) return true;
        if (sPrivacyDialog != null && (pa == null || pa.isDestroyed())) {
            sPrivacyDialog = null; sPrivacyActivity = null; // R28 orphan
        }
        Activity sa = sStartupActivity == null ? null : sStartupActivity.get();
        if (sStartupDialog != null && sStartupDialog.isShowing()
                && sa != null && !sa.isFinishing() && !sa.isDestroyed()) return true;
        if (sStartupDialog != null && (sa == null || sa.isDestroyed())) {
            sStartupDialog = null; sStartupActivity = null;
        }
        if (sSharingZip.get()) return true; // R28 progress tracked
        return sDialog != null && sDialog.isShowing()
                && a != null && !a.isFinishing() && !a.isDestroyed();
    }

    private static File logsDir(Activity activity) {
        // (Ronda 3, auditor G.) getExternalFilesDir() returns null when
        // external storage is not mounted; GameFiles and DlcAssets already
        // guard this, LogsDialog did not -- new File(null, "logs") throws
        // NPE and the crash guard/report in onCreate would crash the app
        // on exactly the launch that should show the report. Fall back to
        // internal files, like GameFiles does (the native side cannot have
        // written crash.txt anywhere in that state either, so the report is
        // simply absent, not lost).
        return GameFiles.logsDir(activity);
    }

    private static File crashFile(Activity activity) { return new File(logsDir(activity), "crash.txt"); }

    private static File gameLog(Activity activity) { return new File(logsDir(activity), BuildConfig.PROJECT + ".log"); }

    /** Tail with declared truncation; null = read error (not empty). */
    private static String tail(Activity activity, File f, int maxBytes) {
        if (f == null || !f.isFile() || f.length() == 0) return "";
        try (java.io.RandomAccessFile raf = new java.io.RandomAccessFile(f, "r")) {
            long len = raf.length();
            long from = Math.max(0, len - maxBytes);
            raf.seek(from);
            byte[] buf = new byte[(int) (len - from)];
            int got = 0;
            while (got < buf.length) {
                int n = raf.read(buf, got, buf.length - got);
                if (n <= 0) break;
                got += n;
            }
            String text = new String(buf, 0, got, java.nio.charset.StandardCharsets.UTF_8);
            if (from > 0) {
                int nl = text.indexOf('\n');
                if (nl >= 0 && nl < 200) text = text.substring(nl + 1);
                text = activity.getString(R.string.log_truncated_note, got, len) + "\n" + text;
            }
            if (got < buf.length) text += "\n[registro truncado durante la lectura]";
            return text;
        } catch (Throwable e) {
            return null;
        }
    }

    private static String section(Activity activity, String title, File f, int cap) {
        String body = tail(activity, f, cap);
        if (body == null) return "--- " + title + " ---\n"
                + activity.getString(R.string.log_read_error) + "\n";
        if (body.isEmpty()) return "";
        return "--- " + title + " ---\n" + body + "\n";
    }

    /**
     * True when the previous run wrote a crash report (libmain.so writes
     * logs/crash.txt from its signal handler; the native side wipes it on a
     * fresh launch, so at SetupActivity time it can only be from last run).
     */
    public static boolean hasCrashReport(Activity activity) {
        File c = crashFile(activity);
        return c != null && c.isFile() && c.length() > 0;
    }

    private static File framesOkFile(Activity activity) { return new File(logsDir(activity), "frames.ok"); }

    /**
     * True when the previous run reached 300 presented guest frames
     * (Ronda 4, auditor E — R4-E1): the presenter writes <logs>/frames.ok
     * when presented_frame_count_ hits 300 in PaintAndPresent — ronda 5,
     * R5-E2 moved the write there from RefreshGuestOutput (antes contaba
     * guest_frame_count_, solo refreshes; ver android_main.cpp, R6-A1),
     * and the native side deletes it on every fresh launch next to
     * crash.txt. A marker therefore means the
     * custom driver booted and presented fine last run, so a crash after
     * that point was not a driver-boot failure and the guard must stay
     * silent — only a crash BEFORE 300 frames blames the driver.
     */
    public static boolean hasFramesOk(Activity activity) {
        File f = framesOkFile(activity);
        return f != null && f.isFile();
    }

    /**
     * Crash guard for custom GPU drivers (PanVK / Turnip), NocturneRecomp
     * pattern: when the last run crashed AND a custom driver is selected,
     * offer to fall back to the system driver BEFORE the game starts — i.e.
     * before any Vulkan instance is created (the native loader runs inside
     * RunAndroidApp, after SetupActivity launches the game). Returns true
     * when the guard dialog was shown (the caller must wait: onDismiss runs
     * the continuation). "Volver al sistema" clears driver.txt + the
     * selection, so the next launch uses the system driver; "Reintentar"
     * keeps the custom driver and continues to the generic crash report.
     * (Ronda 4, R4-E1:) the guard only fires when the crashed run never
     * reached 300 presented frames (no <logs>/frames.ok): a crash after
     * 300 frames proves the driver booted and presented, so it was not a
     * driver-boot failure and the generic report is shown instead.
     */
    public static boolean showDriverCrashGuardIfAny(Activity activity, Runnable onDismiss) {
        // (Caza ronda 7, A4-R7-03.) Same guard as show() (A4-R6-07):
        // without it, a show() on a finishing/destroyed activity throws
        // WindowManager$BadTokenException. This gate runs first in
        // onCreate, so the activity has just been born -- narrow window,
        // same class as the four sites A4-R6-07 closed.
        if (activity.isFinishing() || activity.isDestroyed()) return false;
        GpuDriver gd = new GpuDriver(activity);
        String slug = gd.selected();
        if (slug == null || !hasCrashReport(activity) || hasFramesOk(activity)) return false;
        String name = gd.selectedDisplayName();
        if (name == null) name = slug;
        final String driverName = name;
        final boolean[] cancelled = {false};
        final boolean[] resetFailed = {false};
        AlertDialog _drvDlg = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setTitle(activity.getString(R.string.gpu_driver_crash_title, driverName))
                .setMessage(activity.getString(R.string.gpu_driver_crash_msg, driverName))
                .setPositiveButton(R.string.gpu_driver_crash_reset, (d, w) -> {
                    try {
                        gd.select(null);
                        Toast.makeText(activity, R.string.gpu_driver_system, Toast.LENGTH_SHORT).show();
                    } catch (Exception e) {
                        resetFailed[0] = true;
                        Toast.makeText(activity, e.toString(), Toast.LENGTH_LONG).show();
                    }
                })
                .setNegativeButton(R.string.gpu_driver_crash_retry, null)
                .setOnCancelListener(d -> cancelled[0] = true)
                .setOnDismissListener(d -> {
                    if (activity.isFinishing() || activity.isDestroyed()) return;
                    if (resetFailed[0]) {
                        // R39: reset failed -> never launch the crashing
                        // driver nor rename crash.txt; finish honestly.
                        Toast.makeText(activity, R.string.err_generic, Toast.LENGTH_LONG).show();
                        activity.finish();
                        return;
                    }
                    if (onDismiss != null) onDismiss.run();
                })
                .create();
        DialogPad.markSafeButton(_drvDlg, AlertDialog.BUTTON_POSITIVE); // R32 safe=volver al sistema
        DialogPad.applyBToNegative(_drvDlg); // R11: B = reintentar, nunca cerrar la app
        sStartupDialog = _drvDlg; sStartupActivity = new WeakReference<>(activity); // R42
        _drvDlg.setOnDismissListener(d -> {
            if (sStartupDialog == _drvDlg) { sStartupDialog = null; sStartupActivity = null; }
            if (activity.isFinishing() || activity.isDestroyed()) return;
            if (resetFailed[0]) {
                Toast.makeText(activity, R.string.err_generic, Toast.LENGTH_LONG).show();
                activity.finish();
                return;
            }
            if (onDismiss != null) onDismiss.run();
        });
        _drvDlg.show();
        return true;
    }

    /**
     * libmain.so writes logs/crash.txt from its signal handler; show it once.
     * Returns true when a report was shown (the caller must wait for the
     * dialog: onDismiss runs after the report is renamed away).
     */
    private static TextView logView(Activity activity) {
        TextView tv = new TextView(activity);
        tv.setText(R.string.log_loading);
        tv.setTextSize(11);
        tv.setTypeface(Typeface.MONOSPACE);
        tv.setTextIsSelectable(true);
        int p = (int) (12 * activity.getResources().getDisplayMetrics().density);
        tv.setPadding(p, p, p, p);
        return tv;
    }

    /** Share/Copy must not dismiss: only OK continues the game. */
    private static void wireShareCopy(Activity activity, AlertDialog dialog,
                                      java.util.function.Supplier<String> text,
                                      String subject) {
        Button share = dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        Button copy = dialog.getButton(AlertDialog.BUTTON_NEUTRAL);
        if (share != null) {
            share.setEnabled(false); // R25 until loaded
            share.setOnClickListener(v -> {
                String t = text.get();
                if (t == null || t.isEmpty()) {
                    Toast.makeText(activity, R.string.log_empty, Toast.LENGTH_SHORT).show();
                    return;
                }
                shareText(activity, subject, t);
            });
        }
        if (copy != null) {
            copy.setEnabled(false); // R25 until loaded
            copy.setOnClickListener(v -> {
                String t = text.get();
                if (t == null || t.isEmpty()) {
                    Toast.makeText(activity, R.string.log_empty, Toast.LENGTH_SHORT).show();
                    return;
                }
                copyText(activity, t);
            });
        }
    }

    private static void enableShareCopy(AlertDialog dialog) {
        Button share = dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        Button copy = dialog.getButton(AlertDialog.BUTTON_NEUTRAL);
        if (share != null) share.setEnabled(true);
        if (copy != null) copy.setEnabled(true);
    }

    public static boolean showCrashReportIfAny(Activity activity, Runnable onDismiss) {
        if (activity.isFinishing() || activity.isDestroyed()) return false;
        File c = crashFile(activity);
        if (!c.isFile() || c.length() == 0) return false;
        TextView tv = logView(activity);
        ScrollView sv = new ScrollView(activity);
        sv.addView(tv);
        final String[] loaded = {""};
        final boolean[] cancelled = {false};
        AlertDialog dialog = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setTitle(R.string.crash_title)
                .setView(sv)
                .setPositiveButton(R.string.share, null)
                .setNeutralButton(R.string.copy, null)
                .setNegativeButton(android.R.string.ok, null)
                .setOnCancelListener(d -> cancelled[0] = true)
                .setOnDismissListener(d -> {
                    if (sStartupDialog == d) { sStartupDialog = null; sStartupActivity = null; } // R42
                    if (!c.renameTo(new File(logsDir(activity), "crash.prev.txt"))) {
                        android.util.Log.w("LogsDialog", "no se pudo renombrar " + c + " a crash.prev.txt");
                    }
                    // R25: Back/cancel dismisses report and continues,
                    // same as B/OK; never exits app surprisingly.
                    if (activity.isFinishing() || activity.isDestroyed()) return;
                    if (onDismiss != null) onDismiss.run();
                })
                .create();
        DialogPad.applyBToNegative(dialog); // R11: B = OK/continuar
        sStartupDialog = dialog; sStartupActivity = new WeakReference<>(activity); // R42
        dialog.show();
        wireShareCopy(activity, dialog, () -> loaded[0], activity.getString(R.string.crash_title));
        WeakReference<Activity> ref = new WeakReference<>(activity);
        Thread _thr_crash_report = new Thread(() -> {
            String report = section(activity, "crash.txt", c, 20000);
            String log = section(activity, "últimas líneas del registro", gameLog(activity), 20000);
            String text = report + log;
            new Handler(Looper.getMainLooper()).post(() -> {
                Activity a = ref.get();
                if (a == null || a.isFinishing() || a.isDestroyed() || !dialog.isShowing()) return;
                loaded[0] = text;
                if (!text.isEmpty()) enableShareCopy(dialog);
                tv.setText(text.isEmpty() ? a.getString(R.string.log_empty) : text);
                sv.post(() -> sv.fullScroll(ScrollView.FOCUS_DOWN));
            });
        }, "crash-report"); try { _thr_crash_report.start(); } catch (Throwable e) { tv.setText(R.string.log_empty); }
        return true;
    }

    public static void show(Activity activity) {
        if (isShowing()) {
            Toast.makeText(activity, R.string.log_loading, Toast.LENGTH_SHORT).show();
            return;
        }
        if (activity.isFinishing() || activity.isDestroyed()) return;
        TextView tv = logView(activity);
        ScrollView sv = new ScrollView(activity);
        sv.addView(tv);
        final String[] loaded = {""};
        AlertDialog dialog = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setTitle(R.string.logs)
                .setView(sv)
                .setPositiveButton(R.string.share, null)
                .setNeutralButton(R.string.copy, null)
                .setNegativeButton(android.R.string.ok, null)
                .create();
        sDialog = dialog;
        sDialogActivity = new WeakReference<>(activity);
        dialog.setOnDismissListener(d -> {
            if (sDialog == dialog) { sDialog = null; sDialogActivity = null; }
        });
        dialog.show();
        wireShareCopy(activity, dialog, () -> loaded[0], BuildConfig.PROJECT + " log");
        WeakReference<Activity> ref = new WeakReference<>(activity);
        Thread _thr_logs_viewer = new Thread(() -> {
            File dir = logsDir(activity);
            StringBuilder sb = new StringBuilder();
            sb.append(section(activity, "último fallo (crash.txt)", crashFile(activity), 20000));
            sb.append(section(activity, "fallo anterior (crash.prev.txt)", new File(dir, "crash.prev.txt"), 8000));
            sb.append(section(activity, "arranque (boot.txt)", new File(dir, "boot.txt"), 8000));
            sb.append(section(activity, "arranque anterior (boot.prev.txt)", new File(dir, "boot.prev.txt"), 4000));
            sb.append(section(activity, "importación (import.txt)", new File(dir, "import.txt"), 8000));
            sb.append(section(activity, "importación anterior (import.prev.txt)", new File(dir, "import.prev.txt"), 4000));
            sb.append(section(activity, "perfil (profile.txt)", new File(dir, "profile.txt"), 8000));
            sb.append(section(activity, BuildConfig.PROJECT + ".log (final)", gameLog(activity), 60000));
            String text = sb.toString();
            new Handler(Looper.getMainLooper()).post(() -> {
                Activity a = ref.get();
                if (a == null || a.isFinishing() || a.isDestroyed() || !dialog.isShowing()) return;
                loaded[0] = text;
                if (!text.isEmpty()) enableShareCopy(dialog);
                tv.setText(text.isEmpty() ? a.getString(R.string.log_empty) : text);
                sv.post(() -> sv.fullScroll(ScrollView.FOCUS_DOWN));
            });
        }, "logs-viewer"); try { _thr_logs_viewer.start(); } catch (Throwable e) { tv.setText(R.string.log_empty); }
    }

    private static void shareText(Activity activity, String subject, String text) {
        // R15: real privacy confirmation before sharing log text.
        AlertDialog privacy = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setMessage(R.string.log_text_privacy)
                .setPositiveButton(android.R.string.ok, (d,w) -> shareTextNow(activity, subject, text))
                .setNegativeButton(android.R.string.cancel, null).create();
        if (isPrivacyShowing()) { Toast.makeText(activity, R.string.op_running, Toast.LENGTH_SHORT).show(); return; } // R32
        sPrivacyDialog = privacy; sPrivacyActivity = new WeakReference<>(activity);
        privacy.setOnDismissListener(d -> { if (sPrivacyDialog == privacy) { sPrivacyDialog = null; sPrivacyActivity = null; } });
        privacy.setOnShowListener(d -> {
            Button pos = privacy.getButton(AlertDialog.BUTTON_POSITIVE);
            pos.setEnabled(false); pos.postDelayed(() -> pos.setEnabled(true), 900);
            privacy.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus();
        });
        privacy.show();
    }
    private static void shareTextNow(Activity activity, String subject, String text) {
        String body = text == null ? "" : text;
        if (body.length() > 50000) { // R32 total incl. header <= 50000
            String hdr = "[texto truncado para compartir; usa Compartir ZIP (últimos 8 MiB por archivo)]\n";
            body = hdr + body.substring(body.length() - (50000 - hdr.length()));
        }
        Intent i = new Intent(Intent.ACTION_SEND);
        i.setType("text/plain");
        i.putExtra(Intent.EXTRA_SUBJECT, subject);
        i.putExtra(Intent.EXTRA_TEXT, body);
        try { activity.startActivity(Intent.createChooser(i, subject)); }
        catch (Throwable e) { copyTextNow(activity, body); }
    }

    public static boolean isSharingZip() { return sSharingZip.get(); }
    private static final java.util.concurrent.atomic.AtomicBoolean sSharingZip =
            new java.util.concurrent.atomic.AtomicBoolean(false);

    private static java.util.List<File> zipCandidates(Activity activity) {
        java.util.List<File> files = new java.util.ArrayList<>();
        File dir = logsDir(activity);
        File log = gameLog(activity);
        if (log != null && log.isFile() && log.length() > 0) files.add(log);
        for (String name : new String[]{"crash.txt", "crash.prev.txt", "profile.txt",
                "boot.txt", "boot.prev.txt", "import.txt", "import.prev.txt"}) {
            File f = new File(dir, name);
            if (f.isFile() && f.length() > 0) files.add(f);
        }
        File settings = GameFiles.settingsFile(activity);
        if (settings.isFile() && settings.length() > 0) files.add(settings);
        // R20: symlinked candidates must stay inside logs/root.
        java.util.List<File> safe = new java.util.ArrayList<>();
        try {
            String logsRoot = dir.getCanonicalPath() + File.separator;
            String settingsParent = settings.getParentFile().getCanonicalPath() + File.separator;
            for (File f : files) {
                String c = f.getCanonicalPath();
                // R21: settings.txt symlink to elsewhere must not pass by tautology.
                boolean okSettings = f.getName().equals("settings.txt") && c.equals(settingsParent + "settings.txt");
                if (c.startsWith(logsRoot) || okSettings) safe.add(f);
            }
        } catch (Exception e) { return safe; }
        return safe;
    }

    public static void shareLogZip(Activity activity) {
        if (activity.isFinishing() || activity.isDestroyed()) return;
        AlertDialog privacy = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setMessage(R.string.log_privacy_confirm)
                .setPositiveButton(android.R.string.ok, (d,w) -> shareLogZipNow(activity))
                .setNegativeButton(android.R.string.cancel, null).create();
        if (isPrivacyShowing()) { Toast.makeText(activity, R.string.op_running, Toast.LENGTH_SHORT).show(); return; } // R32
        sPrivacyDialog = privacy; sPrivacyActivity = new WeakReference<>(activity);
        privacy.setOnDismissListener(d -> { if (sPrivacyDialog == privacy) { sPrivacyDialog = null; sPrivacyActivity = null; } });
        privacy.setOnShowListener(d -> {
            Button pos = privacy.getButton(AlertDialog.BUTTON_POSITIVE);
            pos.setEnabled(false); pos.postDelayed(() -> pos.setEnabled(true), 900);
            privacy.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus();
        });
        privacy.show();
    }
    private static void shareLogZipNow(Activity activity) {
        if (activity.isFinishing() || activity.isDestroyed()) return;
        if (!sSharingZip.compareAndSet(false, true)) {
            Toast.makeText(activity, R.string.log_zip_preparing, Toast.LENGTH_SHORT).show();
            return;
        }
        java.util.List<File> candidates = zipCandidates(activity);
        if (candidates.isEmpty()) {
            sSharingZip.set(false);
            Toast.makeText(activity, R.string.log_zip_missing, Toast.LENGTH_SHORT).show();
            return;
        }
        final WeakReference<Activity> selfRef = new WeakReference<>(activity);
        final Context appCtx = activity.getApplicationContext();
        final java.util.concurrent.atomic.AtomicBoolean zipCancel =
                new java.util.concurrent.atomic.AtomicBoolean(false);
        final AlertDialog progress = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setMessage(R.string.log_zip_privacy)
                .setCancelable(true)
                .setNegativeButton(android.R.string.cancel, (d, w) -> zipCancel.set(true))
                // R9: Back used to dismiss without cancelling; the
                // chooser still appeared afterwards.
                .setOnCancelListener(d -> zipCancel.set(true))
                .create();
        try { progress.show(); }
        catch (Throwable e) { sSharingZip.set(false); return; }
        Thread _thr_share_log_zip = new Thread(() -> {
            File zip = null;
            String error = null;
            try {
                zip = LogZipProvider.newZipFile(appCtx);
                writeLogZip(appCtx, candidates, zip, zipCancel);
                LogZipProvider.pruneOldZips(appCtx, zip);
            } catch (Throwable e) {
                error = e.toString();
                if (zip != null) zip.delete();
            }
            final String failure = error;
            final File zipFinal = zip;
            new Handler(Looper.getMainLooper()).post(() -> {
                // R5: release only once the chooser is about to launch,
                // so a second ZIP cannot prune the first before the
                // receiver opens it.
                sSharingZip.set(false);
                try { progress.dismiss(); } catch (Throwable ignored) { }
                Activity a = selfRef.get();
                if (a == null || a.isFinishing() || a.isDestroyed()) return;
                if (failure != null) {
                    if (failure.contains("cancelado")) return;
                    Toast.makeText(a, a.getString(R.string.log_zip_failed, failure),
                            Toast.LENGTH_LONG).show();
                    return;
                }
                // R18: cancel during close/prune must not share.
                if (zipCancel.get()) { if (zipFinal != null) zipFinal.delete(); return; }
                if (zipFinal != null) shareZip(a, zipFinal);
            });
        }, "share-log-zip"); try { _thr_share_log_zip.start(); } catch (Throwable e) { sSharingZip.set(false); try { progress.dismiss(); } catch (Throwable ignored) { } Toast.makeText(activity, R.string.err_generic, Toast.LENGTH_LONG).show(); } // R41
    }

    /** ZIP with snapshot sizes, per-file caps counted while writing, and a
     *  LEEME declaring every truncation. Atomic rename over destination. */
    private static void writeLogZip(Context ctx, java.util.List<File> files, File zip,
            java.util.concurrent.atomic.AtomicBoolean cancel)
            throws java.io.IOException {
        File zipTmp = new File(zip.getParentFile(), zip.getName() + ".tmp");
        StringBuilder readme = new StringBuilder();
        readme.append("Registro de Child of Light (incluye ajustes y perfil: no lo compartas en público si no quieres). Solo settings.txt va redactado; otros registros pueden incluir rutas y nombres de archivos.\nFecha: ")
                .append(new java.util.Date()).append("\nVersión: ")
                .append(BuildConfig.VERSION_NAME).append("\n\n");
        int entries = 0;
        long needed = 0;
        for (File f : files) needed += Math.min(f.length(), 8L << 20) + 65536;
        if (zip.getParentFile() != null
                && zip.getParentFile().getUsableSpace() < needed)
            throw new java.io.IOException("sin espacio para el ZIP de registros");
        try (java.io.FileOutputStream out = new java.io.FileOutputStream(zipTmp);
             java.util.zip.ZipOutputStream zos = new java.util.zip.ZipOutputStream(out)) {
            byte[] buf = new byte[8192];
            for (File f : files) {
                if (cancel.get()) throw new java.io.IOException("cancelado");
                long snapshot = f.length();
                long cap = 8L << 20;
                long from = Math.max(0, snapshot - cap);
                long budget = snapshot - from;
                if (f.getName().equals("settings.txt")) {
                    // R10: redact env.* values (may hold secrets) in ZIP copy.
                    long w2 = 0;
                    java.io.ByteArrayOutputStream settingsBuf =
                            new java.io.ByteArrayOutputStream();
                    // R12: bounded input: never materialize a giant line.
                    try (java.io.InputStream rawIn = new java.io.FileInputStream(f)) {
                        byte[] all = new byte[(int) Math.min(cap + 65536, Math.max(0, snapshot))];
                        int got = 0, rn;
                        while (got < all.length && (rn = rawIn.read(all, got, all.length - got)) != -1) got += rn;
                        if (snapshot > all.length) readme.append(f.getName()).append(": truncado a 8 MiB\n");
                        String[] lines = new String(all, 0, got, java.nio.charset.StandardCharsets.UTF_8).split("\n", -1);
                        for (String line : lines) {
                            if (cancel.get()) throw new java.io.IOException("cancelado");
                            String t = line.trim();
                            String lk = t.contains("=") ? t.substring(0, t.indexOf('=')).trim().replaceFirst("^#+\\s*", "").toLowerCase(java.util.Locale.US) : "";
                            String lv = t.contains("=") ? t.substring(t.indexOf('=') + 1).toLowerCase(java.util.Locale.US) : t.toLowerCase(java.util.Locale.US);
                            boolean valueSecret = lv.contains("://") || lv.contains("bearer ")
                                    || lv.contains("token=") || lv.contains("password=")
                                    || (!t.contains("=") && t.length() > 40);
                            if (valueSecret && !t.contains("=")) line = "<redactado>";
                            else if ((lk.startsWith("env.") || lk.contains("token") || lk.contains("secret")
                                    || lk.contains("password") || lk.contains("clave")
                                    || lk.contains("api_key") || lk.contains("auth")
                                    || lk.contains("credential") || lk.contains("key")
                                    || lk.contains("secreto") || lk.contains("contrase")
                                    || lk.contains("private") || lk.contains("bearer")
                                    || lk.contains("session") || lk.contains("cookie")
                                    || lk.endsWith("_root") || lk.endsWith("_path")
                                    || lk.endsWith("_dir") || lk.equals("cl") || lk.equals("log_file")
                                    || lk.equals("gpu_plugin") || lk.equals("hid_mappings_file")
                                    || lk.equals("dump_source") || lk.equals("dump_path")
                                    || lk.contains("bearer ") || lk.contains("://") || valueSecret)
                                    && t.contains("="))
                                line = line.substring(0, line.indexOf('=') + 1) + "<redactado>";
                            byte[] lb = (line + "\n").getBytes(java.nio.charset.StandardCharsets.UTF_8);
                            // R11: same 8 MiB cap as every other file;
                            // a giant line is truncated, never OOM.
                            if (w2 + lb.length > cap) {
                                int room = (int) Math.max(0, cap - w2);
                                if (room > 0) { settingsBuf.write(lb, 0, room); w2 += room; }
                                readme.append(f.getName()).append(": truncado a 8 MiB\n");
                                break;
                            }
                            settingsBuf.write(lb); w2 += lb.length;
                        }
                    } catch (java.io.IOException e) {
                        if ("cancelado".equals(e.getMessage())) throw e;
                        // R15: nothing was written to ZIP yet, LEEME true.
                        readme.append(f.getName()).append(": omitido (").append(e).append(")\n");
                        continue;
                    }
                    java.util.zip.ZipEntry se = new java.util.zip.ZipEntry(f.getName());
                    se.setTime(f.lastModified()); zos.putNextEntry(se);
                    zos.write(settingsBuf.toByteArray());
                    zos.closeEntry(); entries++;
                    readme.append(f.getName()).append(": ").append(w2).append(" bytes (env.* redactado)\n");
                    continue;
                }
                java.util.zip.ZipEntry entry = new java.util.zip.ZipEntry(f.getName());
                entry.setTime(f.lastModified());
                zos.putNextEntry(entry);
                long written = 0; long actuallySkipped = 0;
                try (java.io.FileInputStream in = new java.io.FileInputStream(f)) {
                    long skip = from;
                    while (skip > 0) {
                        if (cancel.get()) throw new java.io.IOException("cancelado");
                        long k = in.skip(skip);
                        if (k <= 0) {
                            int one = in.read();
                            if (one == -1) break;
                            k = 1;
                        }
                        skip -= k;
                    }
                    actuallySkipped = from - skip;
                    int n;
                    while (written < budget && (n = in.read(buf, 0,
                            (int) Math.min(buf.length, budget - written))) != -1) {
                        if (cancel.get()) throw new java.io.IOException("cancelado");
                        zos.write(buf, 0, n);
                        written += n;
                    }
                }
                zos.closeEntry();
                entries++;
                readme.append(f.getName()).append(": ").append(written)
                        .append(" de ").append(snapshot).append(" bytes");
                if (actuallySkipped > 0) readme.append(" (omitidos los primeros ").append(actuallySkipped).append(")");
                readme.append("\n");
            }
            if (entries == 0) throw new java.io.IOException("sin registros");
            zos.putNextEntry(new java.util.zip.ZipEntry("LEEME.txt"));
            zos.write(readme.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8));
            zos.closeEntry();
            zos.finish();
            out.getFD().sync();
        } catch (Throwable e) { // R30 OOM also cleans tmp
            zipTmp.delete();
            throw e;
        }
        if (!zipTmp.renameTo(zip)) {
            zipTmp.delete();
            throw new java.io.IOException("no se pudo instalar el ZIP");
        }
    }

    private static void shareZip(Activity activity, File zip) {
        try {
            Uri uri = LogZipProvider.zipUri(activity, zip);
            Intent i = new Intent(Intent.ACTION_SEND);
            i.setType("application/zip");
            i.putExtra(Intent.EXTRA_STREAM, uri);
            i.putExtra(Intent.EXTRA_SUBJECT, BuildConfig.PROJECT + " log");
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            i.setClipData(android.content.ClipData.newUri(
                    activity.getContentResolver(), zip.getName(), uri));
            activity.startActivity(Intent.createChooser(i,
                    activity.getString(R.string.log_share_zip)));
        } catch (Throwable e) {
            Toast.makeText(activity, e.toString(), Toast.LENGTH_LONG).show();
        }
    }

    private static void copyText(Activity activity, String text) {
        AlertDialog privacy = DialogPad.builder(activity, R.style.AppDialogTheme)
                .setMessage(R.string.log_copy_privacy)
                .setPositiveButton(android.R.string.ok, (d,w) -> copyTextNow(activity, text))
                .setNegativeButton(android.R.string.cancel, null).create();
        if (isPrivacyShowing()) { Toast.makeText(activity, R.string.op_running, Toast.LENGTH_SHORT).show(); return; } // R32
        sPrivacyDialog = privacy; sPrivacyActivity = new WeakReference<>(activity);
        privacy.setOnDismissListener(d -> { if (sPrivacyDialog == privacy) { sPrivacyDialog = null; sPrivacyActivity = null; } });
        privacy.setOnShowListener(d -> {
            Button pos = privacy.getButton(AlertDialog.BUTTON_POSITIVE);
            pos.setEnabled(false); pos.postDelayed(() -> pos.setEnabled(true), 900);
            privacy.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus();
        });
        privacy.show();
    }
    private static void copyTextNow(Activity activity, String text) {
        try {
            String body = text == null ? "" : text;
            if (body.length() > 100000) {
                String head = "[texto truncado para copiar; usa Compartir ZIP (últimos 8 MiB por archivo)]\n";
                body = head + body.substring(body.length() - (100000 - head.length())); // R39 cap includes header
            }
            android.content.ClipboardManager cm = (android.content.ClipboardManager)
                    activity.getSystemService(Activity.CLIPBOARD_SERVICE);
            if (cm == null) throw new IllegalStateException("sin portapapeles");
            android.content.ClipData clip = android.content.ClipData.newPlainText("log", body);
            if (android.os.Build.VERSION.SDK_INT >= 33) {
                android.os.PersistableBundle extras = new android.os.PersistableBundle();
                extras.putBoolean(android.content.ClipDescription.EXTRA_IS_SENSITIVE, true);
                clip.getDescription().setExtras(extras);
            }
            cm.setPrimaryClip(clip);
            Toast.makeText(activity, R.string.copied, Toast.LENGTH_SHORT).show();
        } catch (Throwable e) {
            Toast.makeText(activity, e.toString(), Toast.LENGTH_LONG).show();
        }
    }
}
