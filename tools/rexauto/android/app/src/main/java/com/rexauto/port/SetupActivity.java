package com.rexauto.port;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.database.Cursor;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.StatFs;
import android.provider.DocumentsContract;
import android.provider.OpenableColumns;
import android.util.Log;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.FileWriter;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.PrintWriter;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.function.Consumer;

/** Launcher + router. FULL entra directo; launcher importa y juega. */
public class SetupActivity extends Activity {
    private static final int REQ_PICK_FILE = 1;
    private static final int REQ_PICK_TREE = 2;
    private static final int REQ_DLC_FILES = 4;
    private static final int REQ_DLC_TREE = 5;

    private TextView status;
    private TextView gameStatus;
    private TextView dlcStatus;
    private TextView dlcDots;
    private String dlcNamesText = "";
    private boolean launcherBuilt; private boolean orphanRestartConfirmed; private boolean orphanDialogShown; private int lastCfgW,lastCfgH,lastCfgOrient,lastCfgDensity; private float lastCfgFont; private String lastCfgLocale; private boolean pendingRebuild;
    private static volatile boolean pickerOpen;
    private static volatile boolean sAdoptionPending; // R37 picker restored after process death
    private static volatile int sPickerReq;
    private static volatile int sQueuedPickerReq; private static volatile Intent sQueuedPickerData;
    private static volatile boolean playClicked;
    private static volatile boolean dialogOpen;
    private static WeakReference<SetupActivity> sDialogOwner, sPickerOwner;
    private static volatile boolean sDeleteInterrupted;
    private static volatile boolean sSaveDeleteInterrupted;
    private int seenStateVersion;
    private final List<Button> alwaysButtons = new ArrayList<>();
    private static volatile String sLastMessage;
    private static volatile boolean sLastError;
    private static volatile int sStateVersion;
    private static volatile long sLastMessageAt;
    private static int sDlcGeneration;
    private ProgressBar progress;
    private Button pickBtn, pickDirBtn;
    private final List<Button> allButtons = new ArrayList<>();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private volatile boolean busy;
    // (Hunt v1.4.6 ronda 4, A4-R4-02.) Cross-instance import guard: busy
    // is per-instance, so pressing Back mid-import and relaunching gave a
    // fresh instance with busy=false that could start a second import over
    // the first one's writes. This static flag is set on the UI thread
    // before the worker starts and cleared in the worker's finally on
    // every path; pickFile/pickFolder/onActivityResult check it as well
    // as busy. Check+set happen on the main thread, so they cannot
    // interleave between two instances.
    private static volatile boolean sImportRunning;
    // R3: one-operation guard with identity. sImportRunning alone let a
    // relaunched instance start adoption over a live import (deleting its
    // staging) and let the first finisher clear another operation's flag.
    static final int OP_NONE = 0, OP_ADOPT = 1, OP_IMPORT = 2, OP_DLC = 3,
            OP_DELETE = 4, OP_SCAN = 5, OP_REMOVE = 6;
    private static final Object OP_LOCK = new Object();
    private static int sOpKind = OP_NONE;
    private static int sOpGen;
    private static int sOpPhase; // 0 cancelable, 1 point of no return, 2 cancelling
    private static final java.util.concurrent.atomic.AtomicBoolean sCancelRequested =
            new java.util.concurrent.atomic.AtomicBoolean(false);
    private static volatile String sOpStatus;
    private static volatile int sDlcInstalledThisOp;
    private static volatile Thread sOpWorker;
    private static volatile boolean sStagingOwned;
    private static volatile long sOpHeartbeatAt;
    static void touchOp() { if (Thread.currentThread() == sOpWorker) sOpHeartbeatAt = android.os.SystemClock.elapsedRealtime(); }
    private static volatile android.os.CancellationSignal sOpSignal;
    static android.os.CancellationSignal opSignal() { return sOpSignal; }
    private static WeakReference<SetupActivity> sUi;
    private Button cancelBtn;
    private View taglineRef, dividerRef, helpRef;
    private Button playBtn;

    /** Acquire the single-operation guard; returns generation or -1. */
    private static int acquireOp(int kind) {
        synchronized (OP_LOCK) {
            if (sImportRunning) return -1;
            sImportRunning = true; sOpKind = kind; sOpPhase = 0; sStagingOwned = false;
            sOpWorker = null; sOpHeartbeatAt = android.os.SystemClock.elapsedRealtime(); sOpSignal = new android.os.CancellationSignal();
            sCancelRequested.set(false); sDlcInstalledThisOp = 0;
            IsoExtractor.setCancelCheck(
                    (kind == OP_IMPORT || kind == OP_DLC || kind == OP_SCAN)
                            ? sCancelRequested::get : null);
            return ++sOpGen;
        }
    }

    /** R34: scan->DLC handoff keeps the guard; releasing between
     *  phases let a relaunched instance play/delete while the DLC
     *  import then mutated state under it. */
    private static boolean transitionOp(int gen, int kind) {
        synchronized (OP_LOCK) {
            if (gen != sOpGen || !sImportRunning) return false;
            sOpKind = kind; sOpPhase = 0;
            sOpHeartbeatAt = android.os.SystemClock.elapsedRealtime();
            return true;
        }
    }

    private static void releaseOp(int gen) {
        synchronized (OP_LOCK) {
            if (gen != sOpGen || !sImportRunning) return;
            sOpGen++; // R5: release is idempotent; a stale finally
            // must never clear a newer operation acquired meanwhile.
            sImportRunning = false; sOpKind = OP_NONE; sOpPhase = 0; sStagingOwned = false;
            sOpWorker = null; sOpSignal = null;
            sCancelRequested.set(false); sOpStatus = null;
            IsoExtractor.setCancelCheck(null);
        }
    }

    private static boolean opCancelable() {
        synchronized (OP_LOCK) {
            return sImportRunning && sOpPhase == 0
                    && (sOpKind == OP_IMPORT || sOpKind == OP_DLC || sOpKind == OP_SCAN);
        }
    }

    /** Point of no return: marker write + promotion. Atomically either
     *  cancellation wins (throw, nothing promoted) or promotion wins
     *  (cancel button stops offering what it cannot do). */
    private static void enterPromoting() {
        synchronized (OP_LOCK) {
            if (sCancelRequested.get()) throw new ImportCancelled();
            sOpPhase = 1;
        }
        SetupActivity a = sUi == null ? null : sUi.get();
        if (a != null) a.ui.post(a::updateCancelButton);
    }

    private static void checkCancelled() {
        if (sCancelRequested.get()) throw new ImportCancelled();
    }
    // SDLActivity cannot be created twice in one process (recreate is
    // disallowed by default and the second onCreate System.exit(0)s).
    // After a game session ends and the user returns to the launcher in
    // the same process, JUGAR must relaunch in a fresh process instead.
    private static boolean sGameLaunchedInProcess;
    // True while a MainActivity instance exists in this process. JUGAR
    // with the game alive in background must bring it to front, never
    // CLEAR_TASK + System.exit(0) over a live session.
    private static volatile boolean sMainAlive;
    private static volatile boolean sMainFinishing;
    // R6: guest thread outliving its destroyed MainActivity. Distinct
    // from sMainAlive: JUGAR must fresh-process, never REORDER_TO_FRONT
    // into a destroyed activity (SDL second onCreate System.exit(0)).
    private static volatile boolean sGuestOrphan;
    private static volatile android.graphics.Bitmap sCover;
    private static volatile boolean sCoverTried;
    private AlertDialog currentDialog;
    private ScrollView leftScrollRef;
    private static final java.util.concurrent.ExecutorService CLEANUP_EXEC =
            java.util.concurrent.Executors.newSingleThreadExecutor(r -> { Thread t=new Thread(r,"cleanup-trash"); t.setDaemon(true); return t; });
    // R42: trash cleanup is tracked; draining rebuilds the home so
    // import pickers return without relaunch, and space checks can
    // wait for the gigabytes cleanup is about to free.
    private static final java.util.concurrent.atomic.AtomicInteger sCleanupPending =
            new java.util.concurrent.atomic.AtomicInteger(0);
    private static void enqueueCleanup(File trash) {
        if (trash == null) return;
        sCleanupPending.incrementAndGet();
        try {
            CLEANUP_EXEC.execute(() -> {
                boolean ok = false;
                try { ok = deleteTreeOk(trash); if (!ok) ok = deleteTreeOk(trash); }
                catch (Throwable e) { Log.w("SetupActivity", "cleanup failed", e); }
                if (!ok) Log.w("SetupActivity", "cleanup incomplete: " + trash);
                if (sCleanupPending.decrementAndGet() == 0) {
                    sStateVersion++;
                    SetupActivity a = sUi == null ? null : sUi.get();
                    if (a != null) a.ui.post(() -> {
                        if (!a.isFinishing() && !a.isDestroyed() && a.launcherBuilt
                                && !sImportRunning && !a.dialogOpen
                                && !GraphicsDialog.isShowing() && !LogsDialog.isShowing())
                            a.buildLauncherScreen();
                    });
                }
            });
        } catch (Throwable e) {
            sCleanupPending.decrementAndGet();
            Log.w("SetupActivity", "cleanup enqueue failed", e);
        }
    }
    private static volatile boolean sDlcRefreshing;
    private static volatile boolean sDlcRefreshPending;

    static void noteMainCreated() {
        sMainAlive = true; sMainFinishing = false;
        // SDL super.onCreate already ran: this process is poisoned for
        // a second MainActivity creation even if it redirects back.
        sGameLaunchedInProcess = true;
    }

    static void noteMainDestroyed() { sMainAlive = false; sMainFinishing = false; }
    static void noteMainFinishing() { sMainFinishing = true; }
    static void noteGuestOrphan() { sMainAlive = false; sGuestOrphan = true; }
    static void noteGuestDead() { sGuestOrphan = false; sGuestThread = null; }
    private static volatile Thread sGuestThread;
    static void noteGuestWatcherFailed(Thread t) { sGuestThread = t; }
    private static boolean gameAlive() {
        if (sGuestOrphan && sGuestThread != null && !sGuestThread.isAlive())
            noteGuestDead();
        return sMainAlive || sGuestOrphan;
    }
    private static boolean tryStart(Thread t) { return tryStart(t, -1); }
    private static boolean tryStart(Thread t, int gen) {
        // R12: only the op's own worker may be registered; a dlc-status
        // refresh relaunching mid-import used to steal the watchdog.
        try { t.start(); int kind; synchronized (OP_LOCK) {
            if (sImportRunning && gen == sOpGen) sOpWorker = t;
            kind = sOpKind;
        }
        if (gen >= 0 && (kind == OP_ADOPT || kind == OP_DELETE || kind == OP_REMOVE))
            armStuckWatchdog(gen); // R42 non-cancelable ops get an exit
        return true; }
        catch (Throwable e) { Log.w("SetupActivity", "thread start failed", e); return false; }
    }

    // --- palette: aurora boreal sobre negro AMOLED -------------------------
    // Azul hielo #8CCBEB, azul lavanda #6578B8, lavanda #A99ACD,
    // turquesa #75D6CE, plata #DCE8F5, fondo #10131D. Nada de amarillo/dorado.
    private static final int COL_BG = 0xFF10131D;
    private static final int COL_LAVENDER = 0xFFA99ACD;
    private static final int COL_TURQUOISE = 0xFF75D6CE;
    private static final int COL_SILVER = 0xFFDCE8F5;
    private static final int COL_MUTED = 0xFFB9C4D6;
    private static final int COL_ERROR = 0xFFE8A0B0;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // R22: picker result survives activity death; restore its guard.
        if (savedInstanceState != null && savedInstanceState.getInt("pickerReq", 0) != 0) {
            pickerOpen = true; sPickerReq = savedInstanceState.getInt("pickerReq", 0);
            sAdoptionPending = true; // R40 result may arrive before crash/driver guard dismiss
            sPickerOwner = new WeakReference<>(this);
        }
        bootMark("SetupActivity.onCreate");
        // (Ronda 4, R4-B2 = R4-E4: mismo enforcement, dos auditores.)
        // Enforce the experimental GPU-driver switch HERE too, like
        // MainActivity does (R3-A1, ronda 3): without this, the crash guard
        // below could offer "Reintentar" with a custom driver while the
        // switch is off, and MainActivity would then silently clear the
        // selection before SDL starts -- the dialog would promise something
        // the next screen voids. Same one-point enforcement (drop the
        // selection, driver.txt + pref); the driver files stay installed.
        // The safety property itself already held (MainActivity enforces
        // before SDL starts on every path); this only makes the guard's
        // offer honest on the SetupActivity-first path. A failed clear
        // leaves prefs + driver.txt consistent (see G-N3) and the guard
        // shows again next launch.
        if (!new GraphicsSettings(this).experimentalGpuDriver()) {
            try {
                GpuDriver gd = new GpuDriver(this);
                // (Hunt v1.4.6 ronda 3, A4-R3-10.) Same stale-driver.txt
                // clear as MainActivity: also clear when only the file
                // survives (see GpuDriver.selected() fallback /
                // driverConfigExists()).
                if (gd.selected() != null || gd.driverConfigExists()) gd.select(null);
            } catch (Exception e) {
                // (Hunt v1.4.6, sweep of R-A-M1.) Same swallowed
                // select(null) as MainActivity: say so instead of
                // launching with a driver the switch claims is off.
                Log.w("SetupActivity", "could not clear selected GPU driver", e);
                Toast.makeText(this, getString(R.string.err_driver_disable,
                        e.getMessage() == null ? e.toString() : e.getMessage()),
                        Toast.LENGTH_LONG).show();
            }
        }
        // Crash guard for custom GPU drivers first (PanVK / Turnip): if the
        // last run crashed with one selected, offer the system driver BEFORE
        // the game starts — before any Vulkan instance is created. Then the
        // generic crash report, then the router. The native side wipes
        // crash.txt on a fresh launch, so the report must be shown (and
        // renamed away) before the game starts. When shown, the router
        // continues on dismiss.
        if (LogsDialog.showDriverCrashGuardIfAny(this, this::continueStartAfterGuard)) return;
        continueStartAfterGuard();
    }

    /**
     * Boot breadcrumb for instant-exit diagnosis: one line per startup
     * stage in logs/boot.txt, included in Compartir ZIP. Never throws.
     */
    private void bootMark(String stage) {
        try {
            File dir = GameFiles.logsDir(this);
            if (!dir.isDirectory() && !dir.mkdirs()) return;
            File bf = new File(dir, "boot.txt");
            if (bf.length() > 262144) {
                File prev = new File(dir, "boot.prev.txt"); prev.delete();
                if (!bf.renameTo(prev)) bf.delete();
            }
            try (java.io.OutputStreamWriter w = new java.io.OutputStreamWriter(
                    new FileOutputStream(bf, true), java.nio.charset.StandardCharsets.UTF_8)) {
                w.write(System.currentTimeMillis() + " " + stage + "\n");
            }
        } catch (Throwable ignored) {
        }
    }

    /** After the driver crash guard: the generic crash report, then the router. */
    private void continueStartAfterGuard() {
        if (LogsDialog.showCrashReportIfAny(this, this::continueStart)) return;
        continueStart();
    }

    /** Router: straight to the game when installed, else the import screen. */
    private void continueStart() {
        if (BuildConfig.FULL && GameFiles.hasValidGameRoot(this)) {
            if (launchGame()) finish();
            else if (!orphanDialogShown) showDeleteInterruptedError(); // R39/R42
            return;
        }
        if (BuildConfig.FULL && orphanDialogShown) return; // R36 not missing asset
        if (BuildConfig.FULL && launchBundledAsset()) {
            // Full build with a usable bundled asset: marker written, game
            // launched, no UI shown at all. Nothing is copied or imported.
            finish();
            return;
        }
        // M-17 (auditoria run #16): en FULL el picker NO existe como opcion
        // — un port oficial no importa el juego. Si el asset empaquetado
        // falta, esta corrupto o es de otro titulo, la APK esta rota y lo
        // unico que el jugador puede hacer es reinstalar. En builds
        // normal/dev, el picker sigue siendo la pantalla de primera vez.
        if (BuildConfig.FULL) {
            if (orphanDialogShown) return;
            showBundledAssetMissingError();
            return;
        }
        // Launcher build: adoption may scan/delete gigabytes; never on UI.
        // R3 C1: never adopt over a live operation (it deleted the live
        // import's staging and cleared its guard). Show the busy home;
        // progress/finish post to the live UI registry instead.
        sUi = new WeakReference<>(this);
        // R17: guards left by a dead instance (sUi moved to us before
        // it died) must not kill JUGAR/Ajustes in this live instance.
        if (!sImportRunning && !busy && currentDialog == null) {
            playClicked = false; dialogOpen = false;
        }
        if (pickerOpen) sAdoptionPending = true; // R37 adopt when picker closes
        if (sMainAlive || sGuestOrphan || pickerOpen) { buildLauncherScreen(); return; }
        sAdoptionPending = false;
        int gen = acquireOp(OP_ADOPT);
        if (gen < 0) { buildLauncherScreen(); return; }
        buildCheckingScreen();
        try {
            Thread _thr_adopt = new Thread(() -> {
                try { adoptPromotedGameIfAny(); }
                catch (Throwable e) { Log.w("SetupActivity", "adoption failed", e); }
                finally { releaseOp(gen); }
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.ui.post(() -> {
                    if (!a.isFinishing() && !a.isDestroyed()) a.buildLauncherScreen();
                });
            }, "adopt-game"); if (!tryStart(_thr_adopt, gen)) { releaseOp(gen); buildLauncherScreen(); }
        } catch (Throwable e) {
            releaseOp(gen);
            buildLauncherScreen();
        }
    }

    /**
     * M-17: FULL build whose bundled asset is unusable (missing, corrupt
     * or wrong title). Never offer the manual import picker: an official
     * port has no import flow. The dialog stays up until the user
     * dismisses it; either way the activity finishes — there is nothing
     * else this screen can do for a broken FULL build.
     */
    /** R39: FULL blocked by interrupted delete gets a dialog + finish,
     *  never an empty activity (black screen) or false reinstall error. */
    private void showDeleteInterruptedError() {
        if (isFinishing() || isDestroyed()) return;
        DialogPad.builder(this, R.style.AppDialogTheme)
                .setMessage(R.string.delete_interrupted)
                .setPositiveButton(android.R.string.ok, (d, w) -> finish())
                .setOnCancelListener(d -> finish())
                .show();
    }

    private void showBundledAssetMissingError() {
        // (Hunt v1.4.6 ronda 8, A4-R8-02.) Residuo de A4-R7-03: el
        // guard exacto del patron A4-R6-07/A4-R7-03 (LogsDialog,
        // GraphicsDialog). Sin el, un show() con la activity
        // terminada/destruida tira WindowManager$BadTokenException.
        // Corre en la cadena de onCreate, misma ventana estrecha que
        // los dos gates que R7-03 si arreglo.
        if (isFinishing() || isDestroyed()) return;
        DialogPad.builder(this, R.style.AppDialogTheme)
                .setMessage(R.string.err_full_missing_asset)
                .setPositiveButton(android.R.string.ok, (d, w) -> finish())
                .setOnCancelListener(d -> finish())
                .show();
    }

    /**
     * Full builds: the game ships inside the APK as the game.stfs asset and
     * is read in place by the VFS (StfsAsset hands its fd to native code in
     * PortApp.onCreate). All this does is verify the asset is really a
     * usable STFS package for this title, write the {@code asset:game.stfs}
     * marker into game_root.txt, and launch the game. Returns false when
     * there is no usable bundled asset — the caller falls back to the
     * manual import screen (dev builds) or shows the reinstall error
     * (FULL builds, M-17).
     */
    private boolean launchBundledAsset() {
        if (!StfsAsset.verifyUsable(getAssets(), BuildConfig.TITLE_ID)) return false;
        // The asset is fine on disk, but if its fd never reached native
        // code (the PortApp handover failed) the game cannot start from
        // it: return false instead of launching into a certain native
        // failure (see GameFiles.hasValidGameRoot). The caller decides
        // what false means: picker on dev, reinstall error on FULL (M-17).
        if (!StfsAsset.isHandedOver()) return false;
        // (Hunt v1.4.6 ronda 2, A4-R2-02.) Tmp + rename, as GpuDriver.select()
        // does for driver.txt: truncating game_root.txt in place left a torn
        // file on a kill/crash mid-write, and the next launch showed the
        // reinstall error instead of booting. The rename runs after the
        // writer closes, so the file it installs is complete.
        File config = GameFiles.configFile(this);
        File tmp = new File(config.getParentFile(), config.getName() + ".tmp");
        try (PrintWriter w = new PrintWriter(new FileWriter(tmp, false))) {
            w.println(GameFiles.ASSET_PREFIX + StfsAsset.ASSET_NAME);
            // (Ronda 5, auditor F — R5-F4.) PrintWriter traga los errores de
            // E/S en silencio: sin checkError() un disco lleno dejaba
            // game_root.txt vacio y el arranque siguiente caia al picker.
            if (w.checkError()) throw new java.io.IOException("write game_root.txt");
        } catch (Exception e) {
            tmp.delete();
            return false;
        }
        if (!tmp.renameTo(config)) {
            tmp.delete();
            return false;
        }
        return launchGame();
    }

    /**
     * 1.69 promoted the extracted game into game/ and only then failed in
     * finish() (promotedXex path bug), so the phone holds a complete
     * install with no game_root.txt. Adopt it instead of forcing a
     * 1.5 GB re-import: valid Title ID header + a non-empty .ipk, then
     * write game_root.txt exactly as finish() does.
     */
    private void adoptPromotedGameIfAny() {
        try {
            File dest = GameFiles.gameDir(this);
            File staging = importStagingDir(dest), backup = importBackupDir(dest);
            File parent = dest.getParentFile();
            boolean cancelledStaging = new File(staging, ".import-cancelled").exists();
            if (cancelledStaging) deleteTreeAsync(staging);
            File saveMarker = new File(parent, "save.deleting");
            if (saveMarker.exists() && !hasSaveData(this)) saveMarker.delete();
            if (!saveMarker.exists()) sSaveDeleteInterrupted = false; // R37 recompute
            if (saveMarker.exists()) {
                sSaveDeleteInterrupted = true;
                noteResult(getString(R.string.delete_save_interrupted), true);
            }
            File marker = new File(parent, "game.deleting");
            if (!marker.exists()) sDeleteInterrupted = false; // R37 recompute
            if (marker.exists()) {
                // Stale marker with nothing left to delete must not block
                // adoption forever; a marker with a game present means a
                // delete was interrupted and still owns the state.
                // R36: same patterns sweep/delete use; unknown listing
                // is interrupted, never stale (resurrection guard).
                boolean trashPresent = parent == null;
                File[] pk = parent == null ? null : parent.listFiles();
                if (pk == null && parent != null && parent.isDirectory()) trashPresent = true;
                if (pk != null) for (File k : pk)
                    if (k.getName().startsWith("game.trash-")
                            || k.getName().startsWith("game.import-parked")
                            || k.getName().startsWith("game.incomplete-")
                            || k.getName().contains(".trash-") && k.getName().length() > 40)
                        trashPresent = true;
                if (!dest.exists() && !GameFiles.dataDir(this).exists()
                        && !GameFiles.configFile(this).exists()
                        && !staging.exists() && !backup.exists()
                        && !trashPresent) {
                    if (!marker.delete() && marker.exists()) {
                        sDeleteInterrupted = true;
                        noteResult(getString(R.string.delete_interrupted), true);
                        return;
                    }
                } else {
                    sDeleteInterrupted = true;
                    noteResult(getString(R.string.delete_interrupted), true);
                    return;
                }
            }
            // Dest first: a promoted new game must never be trashed to
            // restore an older backup just because game_root.txt still
            // pointed at the old subpath.
            File destXex = findValidXex(dest, 0);
            // R7: dest only wins when COMPLETE (manifest). An incomplete
            // dest must not trash a complete staging/backup.
            if (destXex != null && !GameFiles.isCompleteGameDir(destXex.getParentFile()))
                destXex = null;
            // R9: a marker-complete staging is a validated reimport whose
            // promotion died; it must be promoted over the old dest, not
            // discarded as R8's dest-wins path did.
            if (destXex != null && hasImportCompleteMarker(staging)) {
                File sx = findValidXex(staging, 0);
                if (sx != null && GameFiles.isCompleteGameDir(sx.getParentFile()))
                    destXex = null;
            }
            if (destXex != null) {
                // Root must point inside dest; a valid root into backup/
                // staging would be deleted below and break JUGAR.
                String rootPath = GameFiles.configuredGameRoot(this);
                String wantRoot = destXex.getParentFile().getCanonicalPath();
                if (rootPath == null || !rootPath.equals(wantRoot)
                        || !GameFiles.hasValidGameRoot(this)) {
                    writeGameRoot(getApplicationContext(), destXex.getParentFile());
                    bootMark("adopted promoted game");
                }
                if (hasImportCompleteMarker(staging))
                    noteResult(getString(R.string.import_discarded), false);
                deleteTreeAsync(staging); deleteTreeAsync(backup);
            } else {
                boolean stagingComplete = hasImportCompleteMarker(staging)
                        && findValidXex(staging, 0) != null
                        && GameFiles.isCompleteGameDir(findValidXex(staging, 0).getParentFile());
                File[] cands = {staging, backup};
                for (File cand : cands) {
                    if (new File(cand, ".import-cancelled").exists()) continue;
                    if (cand == backup && stagingComplete && staging.exists()) {
                        // New complete staging failed to promote: never
                        // restore old backup over it or delete it.
                        noteResult(getString(R.string.import_discarded), true);
                        break;
                    }
                    if (cand == staging && !hasImportCompleteMarker(cand)
                            && !hasImportValidatedMarker(cand)) continue;
                    File x = findValidXex(cand, 0);
                    if (x == null || !GameFiles.isCompleteGameDir(x.getParentFile())) continue;
                    File trash = null;
                    if (dest.exists()) {
                        trash = new File(parent,
                                "game.trash-" + System.currentTimeMillis());
                        if (!dest.renameTo(trash)) continue;
                    }
                    if (cand.renameTo(dest)) {
                        // R10: old dest only dies after promotion wins.
                        if (trash != null) deleteTreeAsync(trash);
                        break;
                    }
                    if (trash != null && !dest.exists()) trash.renameTo(dest);
                }
                if (!GameFiles.hasValidGameRoot(this)) {
                    File xex = findValidXex(dest, 0);
                    if (xex != null && GameFiles.isCompleteGameDir(xex.getParentFile())) {
                        writeGameRoot(getApplicationContext(), xex.getParentFile());
                        bootMark("adopted promoted game");
                    }
                }
                String adoptedRoot = GameFiles.configuredGameRoot(this);
                boolean rootInDest = false;
                try {
                    rootInDest = adoptedRoot != null && new File(adoptedRoot).getCanonicalPath()
                            .startsWith(dest.getCanonicalPath() + File.separator)
                            || adoptedRoot != null && new File(adoptedRoot).getCanonicalPath()
                            .equals(dest.getCanonicalPath());
                } catch (Exception ignored) { }
                if (GameFiles.hasValidGameRoot(this) && rootInDest) {
                    if (!stagingComplete) deleteTreeAsync(staging);
                    deleteTreeAsync(backup);
                } else if (staging.exists()
                        && !hasImportCompleteMarker(staging)) {
                    // R11: a COMPLETE staging whose marker write died
                    // (disk full) is conserved for adoption/retry, not
                    // swept; only truly partial staging is swept.
                    File sx2 = findValidXex(staging, 0);
                    if (sx2 == null || !GameFiles.isCompleteGameDir(sx2.getParentFile()))
                        deleteTreeAsync(staging);
                }
            }
            // Sweep orphaned trash + DLC tmp from process death.
            File[] kids = parent == null ? null : parent.listFiles();
            boolean sKeptIncomplete = false;
            if (kids != null) java.util.Arrays.sort(kids, (a,b)->Long.compare(b.lastModified(),a.lastModified()));
            if (kids != null) for (File k : kids) {
                if (!(k.getName().startsWith("game.cancelled-")
                        || k.getName().startsWith("game.trash-")
                        || k.getName().startsWith("game.import-parked")
                        || k.getName().startsWith("game.incomplete-")
                        || k.getName().contains(".trash-") && k.getName().length() > 40)) continue;
                // R17: incomplete orphans only swept once a valid root
                // exists; parked/trash complete copies restore below.
                if (k.getName().startsWith("game.incomplete-")) {
                    if (GameFiles.hasValidGameRoot(this) || sKeptIncomplete) deleteTreeAsync(k);
                    else sKeptIncomplete = true;
                    continue;
                }
                // R11: a trash holding the only complete copy (restore
                // failed / process died mid-promotion) is restored,
                // never swept.
                if (new File(k, ".import-cancelled").exists()) { deleteTreeAsync(k); continue; }
                if (!GameFiles.hasValidGameRoot(this)) {
                    File tx = findValidXex(k, 0);
                    // R17: incomplete dest (even with valid xex) must
                    // not cause the only complete copy to be swept.
                    File aside = null;
                    if (tx != null && GameFiles.isCompleteGameDir(tx.getParentFile())
                            && dest.exists()) {
                        aside = new File(parent, "game.incomplete-"
                                + java.util.UUID.randomUUID());
                        if (!dest.renameTo(aside)) aside = null;
                    }
                    if (tx != null && GameFiles.isCompleteGameDir(tx.getParentFile())
                            && !dest.exists() && k.renameTo(dest)) {
                        File dx = findValidXex(dest, 0);
                        if (dx != null && GameFiles.isCompleteGameDir(dx.getParentFile())) {
                            writeGameRoot(getApplicationContext(), dx.getParentFile());
                            if (aside != null) { File a2 = aside;
                                enqueueCleanup(a2); }
                            continue;
                        }
                    }
                    // R25 rollback aside if restore did not confirm.
                    if (aside != null && aside.exists() && !dest.exists())
                        aside.renameTo(dest);
                    // R17: complete candidate + no valid root: keep it,
                    // never sweep the only complete copy.
                    if (tx != null && GameFiles.isCompleteGameDir(tx.getParentFile()))
                        continue;
                }
                deleteTreeAsync(k);
            }
            // R20: Aurora pending from a killed folder import: commit
            // only with a valid root and no cancelled staging; never
            // resurrect cancelled art, never leave it orphaned.
            // R42: death mid-extract leaves .part/.new orphans forever.
            File auroraDir = auroraArtFile(this).getParentFile();
            if (auroraDir != null) {
                new File(auroraDir, "aurora.jpg.pending.part").delete();
                new File(auroraDir, "aurora.jpg.new.part").delete();
                new File(auroraDir, "aurora.jpg.part").delete();
            }
            File auroraPending = new File(auroraArtFile(this).getParentFile(), "aurora.jpg.pending");
            if (auroraPending.isFile()) {
                // R36: death after promotion moved marker into dest;
                // valid root + no cancelled staging still confirms.
                // R37: dest/!staging.exists() do not prove provenance
                // (.import-complete stays in dest forever; cancelled
                // staging was just deleted above). Confirm only from a
                // complete, non-cancelled staging still present; death
                // after promotion keeps the previous art (safe).
                if (GameFiles.hasValidGameRoot(this)
                        && !cancelledStaging
                        && hasImportCompleteMarker(staging)
                        && validateAuroraJpeg(auroraPending))
                    commitPendingAuroraArt(this);
                else auroraPending.delete();
            }
            File dlcDir = DlcAssets.dlcDir(this);
            File[] dlcs = dlcDir.listFiles();
            // R39: async-delete trash orphaned by process death never
            // matched the .tmp/.prev sweep; under OP_ADOPT it is safe.
            if (dlcs != null) for (File k : dlcs)
                if (k.getName().contains(".trash-")) deleteTreeAsync(k);
            // R37: cancelled DLC staging is deleted, never promoted.
            File dlcCancelled = new File(dlcDir, ".dlc-cancelled");
            if (dlcCancelled.exists()) {
                // R41: synchronous under OP_ADOPT; marker survives a
                // failed cleanup so cancelled DLC cannot promote later.
                // R42: unknown listing is not a clean sweep; marker
                // must survive or cancelled .tmp can promote later.
                boolean cleaned = dlcs != null || !dlcDir.exists();
                if (dlcs != null) for (File k : dlcs) {
                    String low = k.getName().toLowerCase(Locale.US);
                    if (low.endsWith(".tmp") || low.endsWith(".prev")
                            || low.endsWith(".part") || low.contains(".spool"))
                        cleaned = deleteTreeOk(k) && cleaned;
                }
                if (cleaned) dlcCancelled.delete();
                dlcs = null;
            }
            if (dlcs != null) {
                // R18: two passes, verified .tmp first regardless of
                // listFiles order; .prev never restores unverified
                // over a good .tmp, dest verified before "dest wins",
                // destination name normalized to upper-case content id.
                // R25 bare lowercase known DLC id -> uppercase if verified.
                for (File k : dlcs) {
                    String nm = k.getName();
                    if (nm.length() != 40) continue;
                    String idu = nm.toUpperCase(Locale.US);
                    if (nm.equals(idu)) continue;
                    DlcAssets.Info infu = DlcAssets.infoForContentId(idu);
                    if (infu == null || DlcAssets.isRemoved(this, idu)) continue;
                    try {
                        if (!infu.md5.equals(DlcAssets.md5HexCancellable(k))) continue;
                        File du = new File(dlcDir, idu);
                        boolean good = du.exists() && infu.md5.equals(DlcAssets.md5HexCancellable(du));
                        if (good) k.delete(); else { if (du.exists()) du.delete(); k.renameTo(du); }
                    } catch (Exception ignored) { }
                }
                for (File k : dlcs) {
                    if (!k.getName().toLowerCase(Locale.US).endsWith(".tmp")) continue;
                    String id0 = k.getName().substring(0, k.getName().length() - 4)
                            .toUpperCase(Locale.US);
                    DlcAssets.Info inf0 = DlcAssets.infoForContentId(id0);
                    File dest0 = new File(dlcDir, id0);
                    File prev0 = new File(dlcDir, id0 + ".prev");
                    boolean promotedTmp = false;
                    try {
                        if (inf0 != null && !DlcAssets.isRemoved(this, id0)
                                && inf0.md5.equals(DlcAssets.md5HexCancellable(k))) {
                            boolean destGood = dest0.exists()
                                    && inf0.md5.equals(DlcAssets.md5HexCancellable(dest0));
                            if (!destGood) {
                                if (dest0.exists()) dest0.delete();
                                if (k.renameTo(dest0)) promotedTmp = true;
                            }
                        }
                    } catch (Exception ignored) { }
                    if (promotedTmp) prev0.delete();
                    else k.delete();
                }
                for (File k : dlcs) {
                    if (!k.exists()) continue;
                    String low25 = k.getName().toLowerCase(Locale.US);
                    if (low25.endsWith(".prev") || low25.endsWith(".part")) {
                        String id = k.getName().substring(0, k.getName().length() - 5)
                                .toUpperCase(Locale.US);
                        File dest2 = new File(dlcDir, id);
                        DlcAssets.Info inf = DlcAssets.infoForContentId(id);
                        boolean restore = false;
                        try {
                            restore = low25.endsWith(".prev") && (!dest2.exists()
                                    || (inf != null && !inf.md5.equals(DlcAssets.md5HexCancellable(dest2))))
                                    && !DlcAssets.isRemoved(this, id)
                                    && inf != null
                                    && inf.md5.equals(DlcAssets.md5HexCancellable(k)); // R29 whitelist
                        } catch (Exception ignored) { }
                        if (restore) { if (dest2.exists()) dest2.delete(); k.renameTo(dest2); }
                        else k.delete();
                    }
                }
            }
        } catch (Exception e) {
            Log.w("SetupActivity", "adoptPromotedGameIfAny failed", e);
        }
    }

    private static void deleteTreeAsync(File f) {
        if (f == null || !f.exists()) return;
        // Only delete a uniquely renamed trash tree. If rename fails,
        // deleting the original path async could race a new import
        // recreating that same path.
        File trash = new File(f.getParentFile(), f.getName() + ".trash-"
                + java.util.UUID.randomUUID());
        if (!f.renameTo(trash)) {
            trash = new File(f.getParentFile(), f.getName() + ".trash-"
                    + java.util.UUID.randomUUID());
            if (!f.renameTo(trash)) {
                Log.w("SetupActivity", "cleanup rename failed: " + f);
                sStateVersion++; // R42 home must not claim it is gone
                return;
            }
        }
        enqueueCleanup(trash);
    }

    private static boolean hasImportCompleteMarker(File staging) {
        File m = new File(staging, ".import-complete");
        if (!m.isFile() || m.length() < 8 || m.length() > 256) return false;
        try {
            byte[] b = java.nio.file.Files.readAllBytes(m.toPath());
            String s = new String(b, java.nio.charset.StandardCharsets.UTF_8);
            if (!s.startsWith("COL1 ")) return false;
            long xexLen = Long.parseLong(s.substring(5).trim());
            File x = findValidXex(staging, 0);
            return x != null && x.length() == xexLen;
        } catch (Exception e) { return false; }
    }

    private static void writeImportCompleteMarker(File staging) throws java.io.IOException {
        File x = findValidXex(staging, 0);
        if (x == null) throw new java.io.IOException("marker without valid xex");
        File m = new File(staging, ".import-complete");
        // Never trust a marker shipped inside the source copy.
        if (m.exists() && !m.delete()) throw new java.io.IOException("stale marker");
        try (FileOutputStream fos = new FileOutputStream(m)) {
            fos.write(("COL1 " + x.length()).getBytes(java.nio.charset.StandardCharsets.UTF_8));
            fos.flush(); fos.getFD().sync();
        }
    }

    // R17: pre-DLC validated marker. Adoption may promote it only
    // when no valid dest exists, so cancelling during DLC never
    // replaces a good install on next launch. .import-complete is
    // written only when promotion actually starts.
    private static void writeImportValidatedMarker(File staging) throws java.io.IOException {
        File x = findValidXex(staging, 0);
        if (x == null) throw new java.io.IOException("marker without valid xex");
        File m = new File(staging, ".import-validated");
        if (m.exists() && !m.delete()) throw new java.io.IOException("stale marker");
        try (FileOutputStream fos = new FileOutputStream(m)) {
            fos.write(("COL1 " + x.length()).getBytes(java.nio.charset.StandardCharsets.UTF_8));
            fos.flush(); fos.getFD().sync();
        }
    }
    private static boolean hasImportValidatedMarker(File staging) {
        File m = new File(staging, ".import-validated");
        if (!m.isFile() || m.length() < 8 || m.length() > 256) return false;
        try {
            String s = new String(java.nio.file.Files.readAllBytes(m.toPath()),
                    java.nio.charset.StandardCharsets.UTF_8);
            if (!s.startsWith("COL1 ")) return false;
            File x = findValidXex(staging, 0);
            return x != null && x.length() == Long.parseLong(s.substring(5).trim());
        } catch (Exception e) { return false; }
    }

    /** Shallowest default.xex with right Title ID and a non-empty .ipk beside it. */
    private static File findValidXex(File dir, int depth) {
        if (dir == null || depth > 12 || !dir.isDirectory()) return null;
        List<File> cands = new ArrayList<>();
        collectXex(dir, depth, cands);
        File best = null; long bestScore = -1;
        for (File f : cands) {
            if (f.length() < (1L << 20)) continue;
            String tid = GameFiles.xexTitleId(f);
            if (tid == null || !tid.equalsIgnoreCase(BuildConfig.TITLE_ID)) continue;
            if (!hasNonEmptyIpk(f.getParentFile())) continue;
            long score = GameFiles.completenessScore(f.getParentFile());
            if (score > bestScore || (score == bestScore && best != null
                    && f.getAbsolutePath().length() < best.getAbsolutePath().length())) {
                best = f; bestScore = score;
            }
        }
        return best;
    }

    private static boolean hasNonEmptyIpk(File dir) {
        File[] kids = dir == null ? null : dir.listFiles();
        long total = 0;
        if (kids != null) for (File k : kids)
            if (k.isFile() && k.getName().toLowerCase(Locale.US).endsWith(".ipk"))
                total = satAdd(total, k.length());
        return total >= (1L << 20);
    }

    /** Completeness gate before promotion: title + data bundles present. */
    private static void validateComplete(Context ctx, File xex) throws Exception {
        checkXexTitle(ctx, xex);
        // R6 manifest: named bundles + floors + IPK magic (GameFiles).
        if (!GameFiles.isCompleteGameDir(xex.getParentFile()))
            throw new Exception(ctx.getString(R.string.err_incomplete_game));
    }

    /** game_root.txt via tmp + rename (shared by finish and adoption). */
    private static void writeGameRoot(Context appCtx, File root) throws java.io.IOException {
        File config = GameFiles.configFile(appCtx);
        File tmp = new File(config.getParentFile(), config.getName() + ".tmp");
        try (java.io.FileOutputStream fos = new java.io.FileOutputStream(tmp);
             PrintWriter w = new PrintWriter(fos)) {
            w.println(root.getAbsolutePath());
            w.flush();
            if (w.checkError()) throw new java.io.IOException("write game_root.txt");
            fos.getFD().sync();
        } catch (java.io.IOException e) {
            tmp.delete();
            throw e;
        }
        if (!tmp.renameTo(config)) {
            tmp.delete();
            throw new java.io.IOException("write game_root.txt");
        }
    }

    /** Any game bytes on disk: dest, staging, backup, parked, trash, incomplete. */
    private static boolean hasAnyGameCopy(Context ctx) {
        File parent = GameFiles.gameDir(ctx).getParentFile();
        if (parent == null) return false;
        File[] kids = parent.listFiles();
        if (kids == null) return false;
        for (File k : kids) {
            String n = k.getName();
            if (n.equals("game") || n.equals("game.old") || n.startsWith("game.import-")
                    || n.startsWith("game.trash-") || n.startsWith("game.incomplete-")
                    || n.contains(".trash-")) {
                if (k.isDirectory()) {
                    File[] inner = k.listFiles();
                    if (inner != null && inner.length > 0) return true;
                }
            }
        }
        return false;
    }
    private static boolean hasSaveData(Context ctx) {
        File data = GameFiles.dataDir(ctx);
        File[] kids = data.listFiles();
        // R41: unknown listing is not "no save"; never clear the
        // interrupted-delete marker on a transient list failure.
        if (kids == null) return data.exists();
        for (File k : kids) {
            if (k.getName().equals("dlc")) continue;
            if (k.getName().equals("0000000000000000") && profileOnlyDlc(k)) continue;
            return true;
        }
        return false;
    }
    private static boolean profileOnlyDlc(File prof) {
        File[] titles = prof.listFiles();
        if (titles == null) return !prof.exists();
        for (File title : titles) {
            if (!title.getName().equalsIgnoreCase(BuildConfig.TITLE_ID)) return false;
            File[] parts = title.listFiles();
            if (parts == null) { if (title.exists()) return false; continue; }
            for (File part : parts) {
                if (part.getName().equals("00000002")) continue;
                if (part.getName().equalsIgnoreCase("Headers")) {
                    File[] hs = part.listFiles();
                    if (hs == null) { if (part.exists()) return false; continue; }
                    for (File h : hs) if (!h.getName().equals("00000002")) return false;
                    continue;
                }
                return false;
            }
        }
        return true;
    }

    private void buildCheckingScreen() {
        status = null; // R39 Back feedback must toast, not write dead view
        launcherBuilt = false;
        android.widget.FrameLayout frame = new android.widget.FrameLayout(this);
        frame.addView(new NightBackgroundView(this, null), // R31 Aurora only in launcher medallion
                new android.widget.FrameLayout.LayoutParams(-1, -1));
        View veil = new View(this); veil.setBackgroundColor(0x9910131D);
        frame.addView(veil, new android.widget.FrameLayout.LayoutParams(-1, -1));
        ProgressBar spin = new ProgressBar(this);
        spin.setIndeterminateTintList(ColorStateList.valueOf(COL_TURQUOISE));
        android.widget.FrameLayout.LayoutParams sp = new android.widget.FrameLayout.LayoutParams(-2, -2);
        sp.gravity = android.view.Gravity.CENTER;
        sp.bottomMargin = (int) (90 * getResources().getDisplayMetrics().density);
        frame.addView(spin, sp);
        TextView t = new TextView(this);
        t.setText(R.string.checking_copy);
        t.setTextSize(18); t.setTextColor(COL_SILVER);
        t.setTypeface(Typeface.create("serif", Typeface.ITALIC));
        t.setGravity(android.view.Gravity.CENTER);
        frame.addView(t, new android.widget.FrameLayout.LayoutParams(-1, -1));
        setContentView(frame); applyImmersive();
    }

    static File auroraArtFile(Context ctx) {
        return new File(new File(ctx.getFilesDir(), "art"), "aurora.jpg");
    }

    /** Aurora hero art extracted from the user's own nxeart package
     *  (nxebg.jpg, 1920x1080) during folder import; never bundled.
     *  Falls back to the 64px title emblem when absent. */
    private android.graphics.Bitmap coverBitmap() {
        if (sCoverTried) return sCover;
        sCoverTried = true;
        try {
            File art = auroraArtFile(this);
            if (!art.isFile()) {
                File prev = new File(art.getParentFile(), "aurora.jpg.prev");
                if (prev.isFile()) prev.renameTo(art);
            }
            if (art.isFile() && art.length() > 0) {
                android.graphics.BitmapFactory.Options bounds =
                        new android.graphics.BitmapFactory.Options();
                bounds.inJustDecodeBounds = true;
                android.graphics.BitmapFactory.decodeFile(art.getAbsolutePath(), bounds);
                if (!"image/jpeg".equals(bounds.outMimeType)
                        || bounds.outWidth < 320 || bounds.outWidth > 4096
                        || bounds.outHeight < 180 || bounds.outHeight > 4096
                        || (long) bounds.outWidth * bounds.outHeight > 8388608L
                        || art.length() > 4194304L) {
                    // R28: provably invalid -> quarantine; transient
                    // failures below keep the file and may retry.
                    art.renameTo(new File(art.getParentFile(), "aurora.jpg.bad"));
                    throw new java.io.IOException("invalid aurora art");
                }
                int sample = 1;
                while ((long) (bounds.outWidth / (sample * 2))
                        * (bounds.outHeight / (sample * 2)) >= 350000L) sample *= 2;
                android.graphics.BitmapFactory.Options opts =
                        new android.graphics.BitmapFactory.Options();
                opts.inSampleSize = sample;
                opts.inPreferredConfig = android.graphics.Bitmap.Config.RGB_565;
                android.graphics.Bitmap b = android.graphics.BitmapFactory
                        .decodeFile(art.getAbsolutePath(), opts);
                if (b != null && b.getWidth() > 0) { sCover = b; return sCover; }
                throw new java.io.IOException("aurora decode null");
            }
        } catch (Throwable e) {
            Log.w("SetupActivity", "aurora art unavailable, emblem fallback", e);
            try { File art = auroraArtFile(this);
                File prev = new File(art.getParentFile(), "aurora.jpg.prev");
                if (!art.isFile() && prev.isFile() && prev.renameTo(art)) {
                    sCoverTried = false; return coverBitmap();
                }
                // R38: no UI retry loop; tried stays until art changes/import clears sCover
            } catch (Throwable ignored) { }
        }
        // R32: Aurora only from the player copy (aurora.jpg); no
        // game art is ever read from APK assets.
        return sCover;
    }

    /**
     * Launcher home / first-run screen (non-FULL builds).
     * Redesign (user 2026-12-17: "parece demasiado minimalista"):
     * night-forest scene drawn in code (gradient sky, moon, stars,
     * pine silhouettes, fireflies -- the Vita-inspired demo adapted to
     * Xbox), big serif title on the left, "TU COPIA" glass card on the
     * right with real game/DLC state, turquoise JUGAR pill. Every
     * visible control is wired to a real effect; nothing decorative
     * pretends to be a function (no achievements/save-ZIP until both
     * are 100% verified). Palette: ice blue, lavender, turquoise,
     * silver on #10131D -- never yellow/gold.
     */
    private void buildLauncherScreen() {
        bootMark("buildLauncherScreen start");
        android.content.res.Configuration _cfg0 = getResources().getConfiguration();
        lastCfgW = _cfg0.screenWidthDp; lastCfgH = _cfg0.screenHeightDp;
        lastCfgOrient = _cfg0.orientation; lastCfgFont = _cfg0.fontScale; lastCfgDensity=_cfg0.densityDpi; lastCfgLocale=_cfg0.getLocales().toLanguageTags();
        helpRef = null; taglineRef = null; dividerRef = null;
        sUi = new WeakReference<>(this);
        allButtons.clear(); alwaysButtons.clear(); playBtn = null; pickBtn = null; pickDirBtn = null;
        // R15: rebuild must not clear live guards (second instance /
        // rotation while a dialog or JUGAR launch is in flight).
        busy = sImportRunning; if (!busy) getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        launcherBuilt = true;
        seenStateVersion = sStateVersion;
        float dp = getResources().getDisplayMetrics().density;
        int pad = (int) (22 * dp);
        boolean validRoot = GameFiles.hasValidGameRoot(this);
        boolean gameReady = validRoot && !sDeleteInterrupted && !sSaveDeleteInterrupted;
        // R18: incomplete/parked copies are present, not "no copy".
        boolean copyPresent = validRoot || hasAnyGameCopy(this);
        // R18: decide by aspect, not 600dp: small-dp 16:9 landscape
        // phones fell into vertical columns.
        android.content.res.Configuration cfg = getResources().getConfiguration();
        boolean landscape = cfg.orientation
                == android.content.res.Configuration.ORIENTATION_LANDSCAPE
                && cfg.screenWidthDp > cfg.screenHeightDp * 1.2f;

        android.widget.FrameLayout frame = new android.widget.FrameLayout(this);
        frame.setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
        // R29 XOR: real Aurora art lives in the medallion only; halo
        // duplicate removed so she appears once, without obstructing.
        NightBackgroundView bg = new NightBackgroundView(this, null);
        bg.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        frame.addView(bg, new android.widget.FrameLayout.LayoutParams(-1, -1));

        LinearLayout columns = new LinearLayout(this);
        columns.setOrientation(landscape ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
        columns.setPadding(pad, (int) (14 * dp), pad, pad);
        final int basePad = pad, baseTop = (int) (14 * dp);
        columns.setOnApplyWindowInsetsListener((v, insets) -> {
            int l, t, r, b;
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets i = insets.getInsetsIgnoringVisibility(
                        WindowInsets.Type.displayCutout() | WindowInsets.Type.systemBars());
                l = i.left; t = i.top; r = i.right; b = i.bottom;
            } else {
                l = insets.getSystemWindowInsetLeft(); t = insets.getSystemWindowInsetTop();
                r = insets.getSystemWindowInsetRight(); b = insets.getSystemWindowInsetBottom();
                android.view.DisplayCutout cut = insets.getDisplayCutout();
                if (cut != null) {
                    l = Math.max(l, cut.getSafeInsetLeft()); t = Math.max(t, cut.getSafeInsetTop());
                    r = Math.max(r, cut.getSafeInsetRight()); b = Math.max(b, cut.getSafeInsetBottom());
                }
            }
            v.setPadding(basePad + l, baseTop + t, basePad + r, basePad + b);
            // WindowInsets.CONSUMED is API 30+; minSdk is 28, where
            // touching the field throws NoSuchFieldError in this
            // listener on first layout (same entry-kick class).
            return Build.VERSION.SDK_INT >= 30
                    ? WindowInsets.CONSUMED : insets.consumeSystemWindowInsets();
        });
        frame.addView(columns, new android.widget.FrameLayout.LayoutParams(-1, -1));

        // Left column scrolls only if font scale / split screen forces it.
        LinearLayout left = new LinearLayout(this);
        left.setOrientation(LinearLayout.VERTICAL);
        left.setGravity(android.view.Gravity.CENTER_VERTICAL);
        TextView edition = new TextView(this);
        edition.setText(R.string.launcher_edition_short);
        edition.setTextSize(12); edition.setTypeface(Typeface.DEFAULT_BOLD);
        edition.setTextColor(0xFF8CCBEB); edition.setLetterSpacing(0.30f);
        left.addView(edition);
        TextView title = new TextView(this);
        title.setText(BuildConfig.GAME_TITLE);
        title.setTextSize(getResources().getConfiguration().fontScale > 1.3f ? 30 : landscape && getResources().getConfiguration().screenHeightDp < 400 ? 38 : landscape ? 44 : 40);
        title.setTypeface(Typeface.create("serif", Typeface.NORMAL));
        title.setTextColor(0xFFF2F7FC); title.setLineSpacing(0, 0.95f);
        title.setPadding(0, (int) (6 * dp), 0, 0);
        left.addView(title);
        TextView tagline = new TextView(this);
        tagline.setText(gameReady ? R.string.tagline_ready : (sDeleteInterrupted || sSaveDeleteInterrupted) ? R.string.delete_interrupted : R.string.tagline_import);
        tagline.setTextSize(15);
        tagline.setTypeface(Typeface.create("serif", Typeface.ITALIC));
        tagline.setTextColor(COL_MUTED);
        tagline.setPadding(0, (int) (4 * dp), 0, (int) (10 * dp));
        taglineRef = tagline; left.addView(tagline);
        View divider = new View(this);
        divider.setBackground(new android.graphics.drawable.GradientDrawable(
                android.graphics.drawable.GradientDrawable.Orientation.LEFT_RIGHT,
                new int[]{COL_TURQUOISE, COL_LAVENDER, 0x00000000}));
        LinearLayout.LayoutParams divLp = new LinearLayout.LayoutParams((int) (150 * dp), (int) (2 * dp));
        divLp.bottomMargin = (int) (14 * dp); divider.setLayoutParams(divLp);
        dividerRef = divider; left.addView(divider);
        if (!gameReady && !copyPresent && !sDeleteInterrupted && !sSaveDeleteInterrupted) {
            TextView help = new TextView(this);
            help.setText(getString(R.string.first_run_help, BuildConfig.GAME_TITLE));
            help.setTextSize(14); help.setTextColor(COL_SILVER);
            help.setPadding(0, 0, 0, (int) (10 * dp));
            helpRef = help; left.addView(help);
        }
        status = new TextView(this);
        status.setTextSize(14); status.setTextColor(COL_SILVER);
        // R9: no live region on status: progress rewrites it every
        // 200 ms and TalkBack queued announcements endlessly, burying
        // Cancel. Results announce once via announceForAccessibility.
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_NONE);
        status.setPadding(0, (int) (10 * dp), 0, 0);
        status.setMaxLines(3); status.setEllipsize(android.text.TextUtils.TruncateAt.END);
        if (sLastMessage != null
                && System.currentTimeMillis() - sLastMessageAt < 10 * 60 * 1000L) {
            status.setText(sLastMessage);
            status.setTextColor(sLastError ? COL_ERROR : COL_TURQUOISE);
        } else if (sDeleteInterrupted || sSaveDeleteInterrupted) {
            status.setText(sSaveDeleteInterrupted && !sDeleteInterrupted
                    ? R.string.delete_save_interrupted : R.string.delete_interrupted);
            status.setTextColor(COL_ERROR);
        } else if (sOpStatus != null) {
            status.setText(sOpStatus);
        }
        status.setFocusable(false); // R30 touch only, no invisible D-pad stop
        status.setOnClickListener(v -> {
            CharSequence txt = status.getText();
            if (txt == null || txt.length() < 80 || dialogOpen || busy || sImportRunning
                    || pickerOpen || playClicked || GraphicsDialog.isShowing()
                    || LogsDialog.isShowing()
                    || com.rexauto.port.gamepad.PadSettingsDialog.isShowing()) return;
            dialogOpen = true; sDialogOwner = new WeakReference<>(this);
            AlertDialog dlg = DialogPad.builder(this, R.style.AppDialogTheme).setMessage(txt)
                    .setPositiveButton(android.R.string.ok, null)
                    .setOnDismissListener(d -> { if (currentDialog == d) { currentDialog = null; dialogOpen = false; } })
                    .create();
            currentDialog = dlg; dlg.show();
        });
        left.addView(status);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setVisibility(View.GONE); progress.setMax(1000);
        progress.setProgressTintList(ColorStateList.valueOf(COL_TURQUOISE));
        progress.setIndeterminateTintList(ColorStateList.valueOf(COL_TURQUOISE));
        LinearLayout.LayoutParams progLp = new LinearLayout.LayoutParams(-1, -2);
        progLp.topMargin = (int) (8 * dp); progress.setLayoutParams(progLp);
        left.addView(progress);
        cancelBtn = button(left, R.string.cancel_import, v -> confirmCancelImport());
        cancelBtn.setTextColor(disabledAware(COL_ERROR));
        cancelBtn.setVisibility(View.GONE);
        alwaysButtons.add(cancelBtn);
        if (gameReady) {
            playBtn = button(left, R.string.play, v -> {
                if (playClicked) return;
                if (busy || sImportRunning || pickerOpen || GraphicsDialog.isDriverPickerOpen() || dialogOpen
                        || GraphicsDialog.isDriverImportRunning()
                        || LogsDialog.isSharingZip()
                        || GraphicsDialog.isShowing() || LogsDialog.isShowing()) {
                    status.setText(R.string.op_running); return;
                }
                if (sDeleteInterrupted || sSaveDeleteInterrupted || !GameFiles.hasValidGameRoot(this)) {
                    status.setText(R.string.delete_interrupted);
                    status.setTextColor(COL_ERROR);
                    buildLauncherScreen(); return;
                }
                playClicked = true;
                for (Button b : allButtons) b.setEnabled(false);
                try { if (launchGame()) finish(); else { playClicked=false; for (Button b: allButtons) b.setEnabled(true); } }
                catch (Throwable e) {
                    playClicked = false;
                    for (Button b : allButtons) b.setEnabled(true);
                    status.setText(R.string.err_generic);
                }
            });
            stylePrimary(playBtn, dp, 20);
        }
        // R12 user order: reimport replaces the copy, so with a ready
        // game it lives ONLY in Opciones avanzadas behind two
        // confirmations, never under JUGAR where a slip opens it.
        if (((sDeleteInterrupted || sSaveDeleteInterrupted) || (!gameReady && copyPresent))) {
            Button resolve = button(left, R.string.resolve_advanced, v -> showAdvancedDialog());
            stylePrimary(resolve, dp, 17);
            resolve.post(() -> resolve.requestFocus());
        }
        if (!gameReady && !copyPresent) {
            pickBtn = button(left, R.string.pick_iso, v -> pickFile());
            pickDirBtn = button(left, R.string.pick_folder, v -> pickFolder());
            stylePrimary(pickBtn, dp, 17);
        }
        ScrollView leftScroll = new ScrollView(this); leftScrollRef = leftScroll;
        leftScroll.setFocusable(false); // R9: focus must land on buttons, not scrolls
        leftScroll.setFillViewport(true);
        leftScroll.setVerticalScrollBarEnabled(true);
        leftScroll.setScrollbarFadingEnabled(false);
        leftScroll.addView(left);
        if (landscape) {
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -1, 1.12f);
            lp.rightMargin = (int) (26 * dp); leftScroll.setLayoutParams(lp);
            // left's parent is leftScroll (ScrollView extends
            // FrameLayout): LinearLayout.LayoutParams here made
            // FrameLayout.onMeasure throw ClassCastException on the
            // first landscape layout -- run #81 kicked out on entry
            // with no UI and no crash.txt (Java crash, native handler
            // never runs). Params must match the PARENT type.
            left.setLayoutParams(new android.widget.FrameLayout.LayoutParams(-1, -2));
        } else {
            leftScroll.setLayoutParams(new LinearLayout.LayoutParams(-1, 0, 1.2f));
        }
        columns.addView(leftScroll);

        // Right: glass card, scroll ONLY inside the card.
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackgroundResource(R.drawable.card_glass);
        boolean compactH = getResources().getConfiguration().screenHeightDp < 420;
        int cardPad = (int) ((compactH ? 10 : 18) * dp);
        card.setPadding(cardPad, cardPad, cardPad, cardPad);
        ScrollView cardScroll = new ScrollView(this);
        cardScroll.setFocusable(false);
        cardScroll.setFillViewport(true);
        cardScroll.setVerticalScrollBarEnabled(true);
        cardScroll.setScrollbarFadingEnabled(false);
        cardScroll.addView(card);
        if (landscape) cardScroll.setLayoutParams(new LinearLayout.LayoutParams(0, -1, 1f));
        else {
            LinearLayout.LayoutParams cp = new LinearLayout.LayoutParams(-1, 0, 1f);
            cp.topMargin = (int) (16 * dp); cardScroll.setLayoutParams(cp);
        }
        LinearLayout cardHead = new LinearLayout(this);
        cardHead.setOrientation(LinearLayout.HORIZONTAL);
        cardHead.setGravity(android.view.Gravity.CENTER_VERTICAL);
        android.graphics.Bitmap cover = coverBitmap();
        if (cover != null) {
            android.widget.ImageView medallion = new android.widget.ImageView(this);
            medallion.setImageBitmap(cover);
            android.graphics.ColorMatrix cm = new android.graphics.ColorMatrix();
            cm.setSaturation(0.35f);
            // R15: blue tint like halo, no gold crown in medallion.
            cm.postConcat(new android.graphics.ColorMatrix(new float[]{
                    0.85f,0,0,0,10, 0,0.95f,0,0,18, 0,0,1.15f,0,35, 0,0,0,1,0}));
            medallion.setColorFilter(new android.graphics.ColorMatrixColorFilter(cm));
            medallion.setScaleType(android.widget.ImageView.ScaleType.CENTER_CROP);
            medallion.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            android.graphics.drawable.GradientDrawable ring =
                    new android.graphics.drawable.GradientDrawable();
            ring.setCornerRadius(18 * dp); ring.setColor(0x00000000);
            ring.setStroke((int) Math.max(2, 2 * dp), 0xFF8CCBEB);
            medallion.setForeground(ring);
            medallion.setClipToOutline(true);
            medallion.setOutlineProvider(new android.view.ViewOutlineProvider() {
                @Override public void getOutline(View v, android.graphics.Outline o) {
                    o.setRoundRect(0, 0, v.getWidth(), v.getHeight(), 18 * dp);
                }
            });
            boolean smallCover = cover.getWidth() < 320;
            // R15: Aurora crop portrait medallion, compact height.
            LinearLayout.LayoutParams mp = new LinearLayout.LayoutParams(
                    (int) ((smallCover ? 56 : compactH ? 54 : 72) * dp),
                    (int) ((smallCover ? 56 : compactH ? 54 : 72) * dp));
            mp.rightMargin = (int) (14 * dp); medallion.setLayoutParams(mp);
            cardHead.addView(medallion);
        }
        LinearLayout headText = new LinearLayout(this);
        headText.setOrientation(LinearLayout.VERTICAL);
        TextView cardTitle = new TextView(this);
        cardTitle.setText(R.string.your_copy);
        cardTitle.setTextSize(13); cardTitle.setTypeface(Typeface.create("serif", Typeface.BOLD));
        cardTitle.setTextColor(0xFF8CCBEB); cardTitle.setLetterSpacing(0.28f);
        headText.addView(cardTitle);
        gameStatus = new TextView(this);
        gameStatus.setText(gameReady ? R.string.game_ready : (sDeleteInterrupted || sSaveDeleteInterrupted) ? R.string.delete_interrupted : copyPresent ? R.string.game_incomplete : R.string.game_missing);
        gameStatus.setTextSize(17); gameStatus.setTypeface(Typeface.DEFAULT_BOLD);
        gameStatus.setTextColor(gameReady ? COL_TURQUOISE : COL_SILVER);
        gameStatus.setPadding(0, (int) (6 * dp), 0, 0);
        headText.addView(gameStatus);
        headText.setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1f));
        gameStatus.setMaxLines(3);
        cardHead.addView(headText);
        card.addView(cardHead);
        dlcDots = new TextView(this);
        dlcDots.setTextSize(18); dlcDots.setTextColor(COL_LAVENDER); dlcDots.setLetterSpacing(0.12f);
        dlcDots.setPadding(0, (int) (6 * dp), 0, 0);
        dlcDots.setMinHeight((int) ((compactH ? 18 : 30) * dp));
        // R16: 360dp landscape card must fit without scroll: dots row
        // folds away in compact height (DLC state button carries it).
        if (compactH) dlcDots.setVisibility(View.GONE);
        card.addView(dlcDots);
        dlcStatus = new TextView(this);
        dlcNamesText = ""; dlcStatus.setText(R.string.dlc_checking);
        dlcStatus.setTextSize(15); dlcStatus.setTextColor(COL_SILVER);
        dlcStatus.setPadding((int) (14 * dp), (int) (2 * dp), (int) (14 * dp), (int) (4 * dp));
        dlcStatus.setGravity(android.view.Gravity.CENTER_VERTICAL);
        dlcStatus.setMinHeight((int) (48 * dp));
        dlcStatus.setAccessibilityDelegate(new View.AccessibilityDelegate() {
            @Override public void onInitializeAccessibilityNodeInfo(View v, android.view.accessibility.AccessibilityNodeInfo info) {
                super.onInitializeAccessibilityNodeInfo(v, info);
                info.setClassName("android.widget.Button");
            }
        });
        dlcStatus.setBackgroundResource(R.drawable.btn_secondary);
        dlcStatus.setContentDescription(getString(R.string.dlc_checking));
        dlcStatus.setFocusable(true);
        dlcDots.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        dlcStatus.setOnClickListener(v -> {
            if (dialogOpen || busy || sImportRunning || pickerOpen || playClicked
                    || GraphicsDialog.isShowing() || LogsDialog.isShowing()
                    || com.rexauto.port.gamepad.PadSettingsDialog.isShowing()) {
                if (status != null) status.setText(R.string.op_running);
                return;
            }
            if (dlcNamesText.isEmpty()) {
                // R37: a refresh already running must not queue a second
                // full MD5 snapshot with no visible feedback.
                if (sDlcRefreshing) { if (status != null) status.setText(R.string.dlc_checking); return; }
                refreshDlcStatus(); return;
            }
            dialogOpen = true; sDialogOwner = new WeakReference<>(this);
            // R37: assign currentDialog or dismiss never clears dialogOpen
            // and the launcher stays dead for the whole session.
            AlertDialog dlg = DialogPad.builder(this, R.style.AppDialogTheme)
                    .setTitle(R.string.dlc_title_plain).setMessage(dlcNamesText)
                    .setPositiveButton(android.R.string.ok, null)
                    .setOnDismissListener(d -> { if (currentDialog == d) { currentDialog = null; dialogOpen = false; } }).create();
            currentDialog = dlg; dlg.show();
        });
        card.addView(dlcStatus);
        // R16 user order: main screen stays minimal -- JUGAR, TU
        // COPIA, DLC state, and only Ajustes + Controles visible.
        // Graphics/driver/DLC-add/logs/ZIP/advanced live in Ajustes;
        // destructive actions stay in advanced, double-confirmed.
        addChipRow(card, dp,
                chip(R.string.settings_title, v -> showSettingsDialog()),
                chip(R.string.pad_options, v -> { if (canAdjust()) com.rexauto.port.gamepad.VirtualPadView.showSettings(this); else if (status != null && !busy && !sImportRunning) { status.setTextColor(COL_LAVENDER); status.setText(R.string.op_running); } }));
        // Destructive actions live ONLY in the advanced zone dialog,
        // far from JUGAR/import, behind two confirmations (user order:
        // an accidental touch here must never delete anything).
        columns.addView(cardScroll);
        setContentView(frame);
        if (status != null && sLastMessage != null
                && System.currentTimeMillis() - sLastMessageAt < 10000)
            status.post(() -> status.announceForAccessibility(sLastMessage));
        applyImmersive();
        columns.requestApplyInsets();
        // Capture the view: a second rebuild queued before this runnable
        // (import finishing during a window resize) nulls the field first.
        final Button focusBtn = playBtn != null ? playBtn : pickBtn;
        if (focusBtn != null) focusBtn.post(() -> focusBtn.requestFocus());
        if (sImportRunning) { setBusy(true); if (sOpStatus == null) status.setText(R.string.op_running); }
        updateCancelButton();
        refreshDlcStatus();
        bootMark("buildLauncherScreen done");
    }

    private static ColorStateList disabledAware(int color) {
        return new ColorStateList(
                new int[][]{{-android.R.attr.state_enabled}, {}},
                new int[]{(color & 0x00FFFFFF) | 0x99000000, color});
    }

    private void stylePrimary(Button b, float dp, int textSize) {
        b.setTextSize(textSize); b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setLetterSpacing(0.18f); b.setTextColor(new ColorStateList(new int[][]{{-android.R.attr.state_enabled},{}}, new int[]{0xB3DCE8F5, 0xFF0B2B2E}));
        b.setBackgroundResource(R.drawable.btn_primary);
        b.setMinHeight((int) (56 * dp));
    }

    private Button chip(int text, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(text); b.setTextSize(14); b.setTextColor(disabledAware(COL_SILVER));
        b.setAllCaps(false); b.setBackgroundResource(R.drawable.btn_secondary);
        b.setMinHeight((int) (48 * getResources().getDisplayMetrics().density));
        b.setMaxLines(2);
        b.setEllipsize(android.text.TextUtils.TruncateAt.END);
        if (android.os.Build.VERSION.SDK_INT >= 26)
            b.setAutoSizeTextTypeUniformWithConfiguration(11, 14, 1,
                    android.util.TypedValue.COMPLEX_UNIT_SP);
        b.setPadding((int) (8 * getResources().getDisplayMetrics().density), 0,
                (int) (8 * getResources().getDisplayMetrics().density), 0); b.setMinWidth(0);
        b.setOnClickListener(l); allButtons.add(b);
        return b;
    }

    private void addChipRow(LinearLayout parent, float dp, Button a, Button b) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams rp = new LinearLayout.LayoutParams(-1, -2);
        rp.topMargin = (int) (2 * dp); rp.bottomMargin = (int) (2 * dp);
        row.setLayoutParams(rp);
        // R15: fixed 1/1 weights, aligned columns.
        LinearLayout.LayoutParams ap = new LinearLayout.LayoutParams(0, -2, 1f);
        ap.rightMargin = (int) (6 * dp); a.setLayoutParams(ap);
        b.setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1f));
        row.addView(a); row.addView(b); parent.addView(row);
    }

    @Override protected void onResume() {
        super.onResume();
        // R9: pickerOpen is cleared in onActivityResult only. Clearing
        // here broke split-screen: the picker lives in the other panel
        // while this activity stays resumed, so JUGAR/delete could run
        // under an open picker and its result resurrect a deleted game.
        sUi = new WeakReference<>(this);
        if (!launcherBuilt || isFinishing() || isDestroyed()) return;
        if (pendingRebuild && !dialogOpen && !GraphicsDialog.isShowing() && !LogsDialog.isShowing() && !com.rexauto.port.gamepad.PadSettingsDialog.isShowing()) { pendingRebuild=false; buildLauncherScreen(); return; }
        if (sStateVersion != seenStateVersion && !dialogOpen && !GraphicsDialog.isShowing() && !LogsDialog.isShowing() && !com.rexauto.port.gamepad.PadSettingsDialog.isShowing()) { pendingRebuild=false; buildLauncherScreen(); return; }
        if (sImportRunning && !busy) { setBusy(true); if (status != null && sOpStatus != null) status.setText(sOpStatus); }
        if (!sImportRunning && busy) setBusy(false);
        updateCancelButton();
    }

    @Override public boolean dispatchTouchEvent(android.view.MotionEvent e) {
        int act = e.getActionMasked();
        if ((act == android.view.MotionEvent.ACTION_DOWN
                || act == android.view.MotionEvent.ACTION_POINTER_DOWN)
                && DialogPad.recentlyDismissed()) return true;
        return super.dispatchTouchEvent(e);
    }
    @Override public boolean dispatchKeyEvent(android.view.KeyEvent e) {
        if (DialogPad.recentlyDismissed()
                && (e.getKeyCode() == android.view.KeyEvent.KEYCODE_BUTTON_A
                    || e.getKeyCode() == android.view.KeyEvent.KEYCODE_DPAD_CENTER
                    || e.getKeyCode() == android.view.KeyEvent.KEYCODE_ENTER
                    || e.getKeyCode() == android.view.KeyEvent.KEYCODE_NUMPAD_ENTER
                    || e.getKeyCode() == android.view.KeyEvent.KEYCODE_SPACE
                    || e.getKeyCode() == android.view.KeyEvent.KEYCODE_BUTTON_B
                    || e.getKeyCode() == android.view.KeyEvent.KEYCODE_ESCAPE
                    || e.getKeyCode() == android.view.KeyEvent.KEYCODE_BACK)) return true; // R32/R36 DOWN+UP
        if (e.getAction() == android.view.KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0) {
            int k = e.getKeyCode();
            if (k == android.view.KeyEvent.KEYCODE_BUTTON_A
                    || k == android.view.KeyEvent.KEYCODE_DPAD_CENTER) {
                View f = getCurrentFocus();
                if (f != null && f.isEnabled() && f.isClickable()) { f.performClick(); return true; }
            }
            if (k == android.view.KeyEvent.KEYCODE_BUTTON_B
                    || k == android.view.KeyEvent.KEYCODE_ESCAPE) {
                onBackPressed(); return true;
            }
        }
        return super.dispatchKeyEvent(e);
    }

    /** R39: Back during a non-cancelable op must name that op; OP_REMOVE
     *  and OP_SCAN used to fall through to "Instalando…". Caller holds OP_LOCK. */
    private int opBusyTextRes() {
        switch (sOpKind) {
            case OP_DELETE: return R.string.op_deleting;
            case OP_REMOVE: return R.string.op_removing;
            case OP_SCAN: return R.string.op_scanning;
            case OP_ADOPT: return R.string.checking_copy;
            default: return R.string.installing_no_cancel;
        }
    }

    @Override public void onBackPressed() {
        if (opCancelable()) { confirmCancelImport(); return; }
        synchronized (OP_LOCK) {
            if (sImportRunning) {
                // R28: adopción tampoco se abandona en silencio.
                if (status != null) {
                    status.setTextColor(COL_LAVENDER);
                    status.setText(opBusyTextRes()); // R39 honest per-op text
                } else {
                    android.widget.Toast.makeText(this, opBusyTextRes(),
                            android.widget.Toast.LENGTH_SHORT).show(); // R32 honest
                }
                return;
            }
        }
        super.onBackPressed();
    }

    private void updateCancelButton() {
        if (cancelBtn == null) return;
        boolean show;
        synchronized (OP_LOCK) {
            show = sImportRunning && sOpPhase != 1
                    && (sOpKind == OP_IMPORT || sOpKind == OP_DLC || sOpKind == OP_SCAN);
            cancelBtn.setEnabled(show && sOpPhase == 0);
            cancelBtn.setText(sOpPhase == 2 ? R.string.cancelling : R.string.cancel_import);
        }
        cancelBtn.setVisibility(show ? View.VISIBLE : View.GONE);
    }

    private void confirmCancelImport() {
        if (!opCancelable() || dialogOpen) return;
        final int genAtOpen;
        synchronized (OP_LOCK) { genAtOpen = sOpGen; }
        dialogOpen = true; sDialogOwner = new WeakReference<>(this);
        currentDialog = DialogPad.builder(this, R.style.AppDialogTheme)
                .setMessage(R.string.cancel_import_confirm)
                .setPositiveButton(R.string.cancel_import_yes, (d, w) -> {
                    synchronized (OP_LOCK) {
                        if (!sImportRunning || genAtOpen != sOpGen) return;
                        if (sOpPhase != 0) {
                            if (status != null) status.setText(R.string.installing_no_cancel);
                            updateCancelButton();
                            return;
                        }
                        sCancelRequested.set(true); sOpPhase = 2;
                        try { File st = importStagingDir(GameFiles.gameDir(getApplicationContext()));
                            if (sOpKind == OP_IMPORT && sStagingOwned && st.isDirectory()) { File cm = new File(st, ".import-cancelled");
                                try (java.io.FileOutputStream o = new java.io.FileOutputStream(cm)) { o.write(1); o.getFD().sync(); } }
                            // R37: DLC cancel marker; death before finally
                            // must not let adoption install cancelled DLC.
                            if (sOpKind == OP_DLC || sOpKind == OP_IMPORT) {
                                File dd = DlcAssets.dlcDir(getApplicationContext());
                                if (dd.isDirectory() || dd.mkdirs()) { File cm = new File(dd, ".dlc-cancelled");
                                    try (java.io.FileOutputStream o = new java.io.FileOutputStream(cm)) { o.write(1); o.getFD().sync(); } }
                            }
                        } catch (Exception ignored) { }
                        // R15: signal now, not 12s later; interrupt
                        // stays in watchdog (more invasive).
                        if (sOpSignal != null) sOpSignal.cancel();
                    }
                    if (status != null) {
                        status.setTextColor(COL_LAVENDER);
                        status.setText(R.string.cancelling);
                    }
                    updateCancelButton();
                    armCancelWatchdog(genAtOpen);
                })
                .setNegativeButton(android.R.string.cancel, null) // R35: FULL has no import UI; never finish here
                .setOnDismissListener(d -> { if (currentDialog == d) { currentDialog = null; dialogOpen = false; } })
                .show();
    }

    /** R11: hard-cancel escalation. Cooperative cancel first; if the
     *  worker is still in phase 2 after 12 s the provider is hung:
     *  cancel the signal + interrupt (FileChannel reads wake with
     *  ClosedByInterruptException, treated as cancel by workers).
     *  After 12 more seconds offer a clean app restart; the guard is
     *  NEVER released under a live zombie (it could write later),
     *  and staging+marker adoption makes process death recoverable. */
    /** R42: adoption/delete/remove are non-cancelable; if heartbeat
     *  stalls, offer a safe restart instead of a dead launcher. The
     *  guard is never released under a live worker. */
    private static void armStuckWatchdog(final int gen) {
        new Handler(Looper.getMainLooper()).postDelayed(() -> {
            synchronized (OP_LOCK) {
                if (!sImportRunning || gen != sOpGen) return;
                if (sOpKind != OP_ADOPT && sOpKind != OP_DELETE && sOpKind != OP_REMOVE) return;
            }
            if (android.os.SystemClock.elapsedRealtime() - sOpHeartbeatAt < 20000) {
                armStuckWatchdog(gen); return;
            }
            SetupActivity live = sUi == null ? null : sUi.get();
            if (live == null || live.isFinishing() || live.isDestroyed()) {
                armStuckWatchdog(gen); return;
            }
            if (dialogOpen || GraphicsDialog.isShowing() || LogsDialog.isShowing()) {
                armStuckWatchdog(gen); return;
            }
            dialogOpen = true; sDialogOwner = new WeakReference<>(live);
            live.currentDialog = DialogPad.builder(live, R.style.AppDialogTheme)
                    .setMessage(R.string.op_hung)
                    .setPositiveButton(R.string.restart_app, (d, which) -> {
                        synchronized (OP_LOCK) {
                            if (!sImportRunning || gen != sOpGen) return;
                        }
                        if (android.os.SystemClock.elapsedRealtime() - sOpHeartbeatAt < 20000) {
                            armStuckWatchdog(gen); return;
                        }
                        android.content.Intent i = live.getPackageManager()
                                .getLaunchIntentForPackage(live.getPackageName());
                        if (i == null) { armStuckWatchdog(gen); return; }
                        i.addFlags(android.content.Intent.FLAG_ACTIVITY_CLEAR_TASK
                                | android.content.Intent.FLAG_ACTIVITY_NEW_TASK);
                        live.startActivity(i);
                        System.exit(0);
                    })
                    .setNegativeButton(R.string.keep_waiting,
                            (d, which) -> armStuckWatchdog(gen))
                    .setOnCancelListener(d -> armStuckWatchdog(gen))
                    .setOnDismissListener(d -> { if (live.currentDialog == d) { live.currentDialog = null; dialogOpen = false; } })
                    .show();
        }, 15000);
    }

    private void armCancelWatchdog(final int gen) { armCancelWatchdog(gen, 0); }
    private void armCancelWatchdog(final int gen, final int tries) {
        // R24: no retry cap while phase2 lives; cap stranded user.
        ui.postDelayed(() -> {
            Thread w; android.os.CancellationSignal sig;
            synchronized (OP_LOCK) {
                if (!sImportRunning || gen != sOpGen || sOpPhase != 2) return;
                w = sOpWorker; sig = sOpSignal;
            }
            if (android.os.SystemClock.elapsedRealtime() - sOpHeartbeatAt < 10000) {
                ui.postDelayed(() -> armCancelWatchdog(gen, tries + 1), 6000); return;
            }
            if (sig != null) sig.cancel();
            if (w != null) w.interrupt();
            ui.postDelayed(() -> {
                synchronized (OP_LOCK) {
                    if (!sImportRunning || gen != sOpGen || sOpPhase != 2) return;
                }
                SetupActivity live = sUi == null ? null : sUi.get();
                if (live == null || live.isFinishing() || live.isDestroyed()) {
                    ui.postDelayed(() -> armCancelWatchdog(gen, tries + 1), 6000); return;
                }
                if (live != this) { live.armCancelWatchdog(gen); return; }
                if (dialogOpen) { ui.postDelayed(() -> armCancelWatchdog(gen, tries + 1), 6000); return; }
                // R35: worker may have woken during the second wait;
                // never offer restart for a progressing worker.
                if (android.os.SystemClock.elapsedRealtime() - sOpHeartbeatAt < 10000) {
                    ui.postDelayed(() -> armCancelWatchdog(gen, tries + 1), 6000); return; }
                dialogOpen = true; sDialogOwner = new WeakReference<>(this);
                currentDialog = DialogPad.builder(this, R.style.AppDialogTheme)
                        .setMessage(R.string.provider_hung)
                        .setPositiveButton(R.string.restart_app, (d, which) -> {
                            synchronized (OP_LOCK) {
                                if (!sImportRunning || gen != sOpGen || sOpPhase != 2) return;
                            }
                            if (android.os.SystemClock.elapsedRealtime() - sOpHeartbeatAt < 10000) {
                                armCancelWatchdog(gen); return; }
                            android.content.Intent i = getPackageManager()
                                    .getLaunchIntentForPackage(getPackageName());
                            if (i == null) {
                                android.widget.Toast.makeText(SetupActivity.this,
                                        R.string.provider_hung, android.widget.Toast.LENGTH_LONG).show();
                                return;
                            }
                            i.addFlags(android.content.Intent.FLAG_ACTIVITY_CLEAR_TASK
                                    | android.content.Intent.FLAG_ACTIVITY_NEW_TASK);
                            startActivity(i);
                            System.exit(0);
                        })
                        .setNegativeButton(R.string.keep_waiting,
                                (d, which) -> armCancelWatchdog(gen))
                        // R15: Back/outside must rearm like keep-waiting,
                        // never leave phase 2 with no watchdog.
                        .setOnCancelListener(d -> armCancelWatchdog(gen))
                        .setOnDismissListener(d -> { if (currentDialog == d) { currentDialog = null; dialogOpen = false; } })
                        .show();
            }, 12000);
        }, 12000);
    }

    private void confirmReimport(boolean folder) {
        if (!canMutate(true) || dialogOpen) return;
        dialogOpen = true; sDialogOwner = new WeakReference<>(this);
        boolean[] secondShown = {false};
        AlertDialog dlg = DialogPad.builder(this, R.style.AppDialogTheme)
                .setMessage(folder ? R.string.reimport_confirm_folder : R.string.reimport_confirm)
                .setPositiveButton(R.string.continue_label, (d, w) -> {
                    secondShown[0] = true;
                    showDestructiveSecond(getString(R.string.reimport_confirm2),
                            R.string.reimport_yes,
                            () -> { if (folder) pickFolder(); else pickFile(); });
                })
                .setNegativeButton(android.R.string.cancel, null)
                .setOnDismissListener(d -> { if (!secondShown[0]) { currentDialog = null; dialogOpen = false; } })
                .create();
        currentDialog = dlg;
        dlg.setOnShowListener(d -> dlg.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus());
        dlg.show();
    }

    /** Ajustes: everything that is not JUGAR/TU COPIA/DLC/Controles. */
    private void showSettingsDialog() {
        if (dialogOpen || playClicked || busy || sImportRunning || pickerOpen
                || LogsDialog.isSharingZip() || GraphicsDialog.isDriverImportRunning()
                || GraphicsDialog.isDriverPickerOpen() || GraphicsDialog.isShowing()
                || LogsDialog.isShowing()
                || com.rexauto.port.gamepad.PadSettingsDialog.isShowing()) { // R32/R38
            if (status != null) status.setText(R.string.op_running);
            return;
        }
        dialogOpen = true; sDialogOwner = new WeakReference<>(this);
        CharSequence[] items = new CharSequence[]{
                getString(R.string.graphics),
                getString(R.string.gpu_driver),
                getString(R.string.dlc_add_files),
                getString(R.string.dlc_add_folder),
                getString(R.string.logs),
                getString(R.string.log_share_zip),
                getString(R.string.advanced_options)};
        AlertDialog dlg = DialogPad.builder(this, R.style.AppDialogTheme)
                .setTitle(R.string.settings_title)
                .setItems(items, (d, w) -> {
                    dialogOpen = false; currentDialog = null;
                    if (w == 0 || w == 1) {
                        if (gameAlive()) { if (status != null) { status.setText(R.string.close_game_first); status.setTextColor(COL_LAVENDER); } }
                        else if (canAdjust()) { if (w == 0) GraphicsDialog.show(this); else GraphicsDialog.showDriverDialog(this); }
                    }
                    else if (w == 2) pickDlcFiles();
                    else if (w == 3) pickDlcFolder();
                    else if (w == 4) { if (!pickerOpen && !busy && !sImportRunning && !LogsDialog.isSharingZip()) LogsDialog.show(this); else if (status != null) status.setText(R.string.op_running); }
                    else if (w == 5) { if (!pickerOpen && !busy && !sImportRunning && !LogsDialog.isSharingZip()) LogsDialog.shareLogZip(this); else if (status != null) status.setText(R.string.op_running); }
                    else showAdvancedDialog();
                })
                .setNegativeButton(android.R.string.cancel, null)
                .setOnDismissListener(d -> { if (currentDialog == d) { currentDialog = null; dialogOpen = false; } })
                .create();
        currentDialog = dlg;
        dlg.show();
    }

    /** Advanced zone: the only home of destructive actions. */
    private void showAdvancedDialog() {
        if (!canMutate(true) || dialogOpen) return;
        dialogOpen = true; sDialogOwner = new WeakReference<>(this);
        boolean ready = GameFiles.hasValidGameRoot(this); // R16 honest items
        // R17: only offer destructive items whose target exists.
        java.util.List<CharSequence> itemList = new java.util.ArrayList<>();
        java.util.List<Integer> actionList = new java.util.ArrayList<>();
        if (ready || hasAnyGameCopy(this)) { itemList.add(getString(R.string.reimport_game_adv)); actionList.add(0);
                     itemList.add(getString(R.string.reimport_folder_adv)); actionList.add(1); }
        // R22: no MD5 on UI; existence/removable is enough for visibility.
        boolean dlcRemovable = DlcAssets.anyRemovable(this);
        boolean dlcUnknown = !DlcAssets.unknownPresentIds(this).isEmpty();
        if (dlcRemovable || dlcUnknown) {
            itemList.add(getString(R.string.dlc_remove)); actionList.add(2); }
        if (hasSaveData(this) || sSaveDeleteInterrupted) {
            itemList.add(getString(R.string.delete_save)); actionList.add(3); }
        if (ready || hasAnyGameCopy(this) || dlcRemovable || sDeleteInterrupted
                || dlcUnknown) {
            itemList.add(getString(R.string.remove_game_dlc)); actionList.add(4); }
        if (itemList.isEmpty()) { dialogOpen = false;
            if (status != null) status.setText(R.string.advanced_empty); return; }
        CharSequence[] items = itemList.toArray(new CharSequence[0]);
        // AlertDialog hides setMessage when a list is present: build a
        // custom view so the warning is actually visible.
        float dp = getResources().getDisplayMetrics().density;
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (20 * dp); box.setPadding(pad, pad, pad, 0);
        TextView warn = new TextView(this);
        warn.setText(R.string.advanced_warning);
        warn.setTextColor(COL_ERROR); warn.setTextSize(15);
        warn.setPadding(0, 0, 0, (int) (12 * dp));
        box.addView(warn);
        android.widget.ListView list = new android.widget.ListView(this);
        list.setAdapter(new android.widget.ArrayAdapter<>(this,
                android.R.layout.simple_list_item_1, items));
        box.addView(list, new LinearLayout.LayoutParams(-1, 0, 1f));
        AlertDialog dlg = DialogPad.builder(this, R.style.AppDialogTheme)
                .setTitle(R.string.advanced_options)
                .setView(box)
                .setNegativeButton(android.R.string.cancel, null)
                .setOnDismissListener(d -> { if (currentDialog == d) { currentDialog = null; dialogOpen = false; } })
                .create();
        currentDialog = dlg;
        list.setOnItemClickListener((parent, view, w, id) -> {
            // R7: OnDismissListener is async; clear synchronously or the
            // dispatched dialog sees dialogOpen=true and returns dead.
            if (currentDialog == dlg) { currentDialog = null; dialogOpen = false; }
            dlg.dismiss();
            int act = actionList.get(w);
            if (act == 0) confirmReimport(false);
            else if (act == 1) confirmReimport(true);
            else if (act == 2) showRemoveDlcDialog();
            else if (act == 3) confirmDeleteSave();
            else confirmRemoveGameAndDlc();
        });
        dlg.show();
        dlg.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus();
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        if (pickerOpen) out.putInt("pickerReq", sPickerReq);
    }
    @Override protected void onDestroy() {
        if (sDialogOwner != null && sDialogOwner.get() == this) {
            dialogOpen = false; playClicked = false; sDialogOwner = null;
            // R37: dismiss even when sUi already moved to another instance.
            if (currentDialog != null) { try { currentDialog.dismiss(); } catch (Throwable ignored) {} currentDialog = null; }
        }
        if (sPickerOwner != null && sPickerOwner.get() == this) {
            // R22: system keeps picker result across recreation.
            if (isFinishing()) { pickerOpen = false; sPickerReq = 0; }
            sPickerOwner = null;
        }
        if (sUi != null && sUi.get() == this) {
            sUi = null;
            // R16: guards belong to the dying instance; its dialogs and
            // picker die with it. Leaving them set dead-locked JUGAR and
            // every adjustment for the rest of the process (Home ->
            // icon after a game, rotation with a dialog open).
            playClicked = false; dialogOpen = false;
            if (currentDialog != null) { try { currentDialog.dismiss(); } catch (Throwable ignored) {} }
            currentDialog = null;
        }
        super.onDestroy();
    }
    @Override public void onConfigurationChanged(android.content.res.Configuration c) {
        super.onConfigurationChanged(c);
        boolean geometry = c.screenWidthDp != lastCfgW || c.screenHeightDp != lastCfgH
                || c.orientation != lastCfgOrient || c.fontScale != lastCfgFont
                || c.densityDpi != lastCfgDensity || !java.util.Objects.equals(c.getLocales().toLanguageTags(), lastCfgLocale);
        lastCfgW = c.screenWidthDp; lastCfgH = c.screenHeightDp;
        lastCfgOrient = c.orientation; lastCfgFont = c.fontScale; lastCfgDensity=c.densityDpi; lastCfgLocale=c.getLocales().toLanguageTags();
        if (geometry && launcherBuilt && !isFinishing() && !isDestroyed()) {
            if (!dialogOpen && !GraphicsDialog.isShowing() && !LogsDialog.isShowing()
                    && !com.rexauto.port.gamepad.PadSettingsDialog.isShowing()) buildLauncherScreen();
            else pendingRebuild = true;
        }
    }

    /** Guard for anything that mutates the copy. */
    private boolean canMutate() { return canMutate(false); }
    /** R11: recovery=true (advanced zone / reimport) is exempt from
     *  sDeleteInterrupted; otherwise an interrupted delete was a
     *  permanent dead end whose own message promised those exits. */
    /** R15: graphics/pad/driver settings do not mutate the copy;
     *  an interrupted delete must not block safe adjustments. */
    private boolean canAdjust() {
        if (playClicked || pickerOpen || dialogOpen || GraphicsDialog.isDriverPickerOpen()
                || GraphicsDialog.isShowing() || LogsDialog.isShowing()
                || com.rexauto.port.gamepad.PadSettingsDialog.isShowing()
                || isFinishing() || isDestroyed()) return false;
        if (busy || sImportRunning || GraphicsDialog.isDriverImportRunning() || LogsDialog.isSharingZip()) {
            if (status != null) { status.setTextColor(COL_LAVENDER); status.setText(R.string.op_running); }
            return false;
        }
        return true;
    }
    private boolean canMutate(boolean recovery) {
        if ((sDeleteInterrupted || sSaveDeleteInterrupted) && !recovery) { if (status != null) { status.setText(sSaveDeleteInterrupted && !sDeleteInterrupted ? R.string.delete_save_interrupted : R.string.delete_interrupted); status.setTextColor(COL_ERROR); } return false; }
        if (playClicked || pickerOpen || dialogOpen || GraphicsDialog.isDriverPickerOpen() || GraphicsDialog.isShowing() || LogsDialog.isShowing() || com.rexauto.port.gamepad.PadSettingsDialog.isShowing() || isFinishing() || isDestroyed()) return false;
        if (GraphicsDialog.isDriverImportRunning() || LogsDialog.isSharingZip()) { // R32 ZIP reads logs/settings
            if (status != null) { status.setTextColor(COL_LAVENDER); status.setText(R.string.op_running); }
            return false;
        }
        if (busy || sImportRunning) { if (status != null) { status.setTextColor(COL_LAVENDER); status.setText(R.string.op_running); } return false; }
        if (gameAlive()) { if (status != null) { status.setText(R.string.close_game_first); status.setTextColor(COL_ERROR); } return false; }
        return true;
    }

    private static void noteResult(String msg, boolean error) {
        sLastMessage = msg; sLastError = error;
        sLastMessageAt = System.currentTimeMillis(); sStateVersion++;
    }

    /**
     * Storybook night scene drawn in original code (no copied assets):
     * deep gradient sky, large soft moon, stars, layered pine hills with
     * fog, turquoise fireflies and a luminous companion orb. Pre-rendered
     * to a Bitmap on size change; density-scaled; no yellow/gold.
     */
    private static final class NightBackgroundView extends View {
        private final android.graphics.Paint paint = new android.graphics.Paint(
                android.graphics.Paint.ANTI_ALIAS_FLAG);
        private android.graphics.Bitmap cached;
        private final android.graphics.Bitmap cover;

        NightBackgroundView(Context ctx) { this(ctx, null); }
        NightBackgroundView(Context ctx, android.graphics.Bitmap cover) {
            super(ctx); this.cover = cover;
        }

        @Override protected void onSizeChanged(int w, int h, int ow, int oh) {
            super.onSizeChanged(w, h, ow, oh);
            android.graphics.Bitmap old = cached; cached = null;
            if (old != null && !old.isRecycled()) old.recycle();
            if (w <= 0 || h <= 0) return;
            android.graphics.Bitmap fresh = null;
            try {
                float scale = Math.min(0.5f, (float) Math.sqrt(1200000.0 / Math.max(1, (long) w * h)));
                int rw = Math.max(1, (int) (w * scale)), rh = Math.max(1, (int) (h * scale));
                fresh = android.graphics.Bitmap.createBitmap(rw, rh,
                        android.graphics.Bitmap.Config.ARGB_8888);
                android.graphics.Canvas cc = new android.graphics.Canvas(fresh);
                cc.scale(scale, scale); drawScene(cc, w, h);
                cached = fresh;
            } catch (OutOfMemoryError e) {
                if (fresh != null && !fresh.isRecycled()) fresh.recycle();
                cached = null;
            }
        }

        @Override protected void onDetachedFromWindow() {
            super.onDetachedFromWindow();
            android.graphics.Bitmap old = cached; cached = null;
            if (old != null && !old.isRecycled()) old.recycle();
        }

        @Override protected void onDraw(android.graphics.Canvas c) {
            if (cached != null && !cached.isRecycled()) {
                paint.setFilterBitmap(true);
                c.drawBitmap(cached, null,
                        new android.graphics.RectF(0, 0, getWidth(), getHeight()), paint);
                paint.setFilterBitmap(false);
            } else {
                // OOM fallback: base gradient only, never the full scene
                // redrawn every frame.
                paint.setShader(new android.graphics.LinearGradient(0, 0, 0, getHeight(),
                        new int[]{0xFF070B16, 0xFF1B2748}, null,
                        android.graphics.Shader.TileMode.CLAMP));
                c.drawRect(0, 0, getWidth(), getHeight(), paint);
                paint.setShader(null);
            }
        }

        private void drawScene(android.graphics.Canvas c, int w, int h) {
            if (w <= 0 || h <= 0) return;
            float dp = getResources().getDisplayMetrics().density;
            paint.setShader(new android.graphics.LinearGradient(0, 0, w * 0.65f, h,
                    new int[]{0xFF070B16, 0xFF10131D, 0xFF1B2748, 0xFF33477A},
                    new float[]{0f, 0.42f, 0.78f, 1f},
                    android.graphics.Shader.TileMode.CLAMP));
            c.drawRect(0, 0, w, h, paint); paint.setShader(null);
            // Game image as soft ambient halo (right/center), never over UI:
            // cover-crop, filtered, alpha-capped, desaturated + blue tint,
            // then a dark veil on the left guarantees text contrast.
            if (cover != null && !cover.isRecycled() && cover.getWidth() >= 320) {
                float dstL = w * 0.30f, dstW = w - dstL, dstH = h * 0.92f;
                float scale = Math.max(dstW / cover.getWidth(), dstH / cover.getHeight());
                float srcW = dstW / scale, srcH = dstH / scale;
                float srcL = Math.max(0, Math.min(cover.getWidth() - srcW, cover.getWidth() * 0.46f - srcW / 2f));
                float srcT = (cover.getHeight() - srcH) / 2f;
                android.graphics.ColorMatrix cm = new android.graphics.ColorMatrix();
                cm.setSaturation(0.55f);
                android.graphics.ColorMatrix tint = new android.graphics.ColorMatrix(new float[]{
                        0.75f,0,0,0,10, 0,0.85f,0,0,18, 0,0,1.15f,0,42, 0,0,0,1,0});
                cm.postConcat(tint);
                paint.setColorFilter(new android.graphics.ColorMatrixColorFilter(cm));
                int haloLayer = c.saveLayer(dstL, 0, w, dstH, null);
                paint.setAlpha(72); paint.setFilterBitmap(true);
                c.drawBitmap(cover,
                        new android.graphics.Rect((int) srcL, (int) srcT, (int) (srcL + srcW), (int) (srcT + srcH)),
                        new android.graphics.RectF(dstL, 0, w, dstH), paint);
                paint.setAlpha(255); paint.setFilterBitmap(false); paint.setColorFilter(null);
                // R6 seam fade: erase halo alpha 0->full across 0.30-0.52w
                paint.setXfermode(new android.graphics.PorterDuffXfermode(
                        android.graphics.PorterDuff.Mode.DST_IN));
                paint.setShader(new android.graphics.LinearGradient(dstL, 0, w * 0.52f, 0,
                        new int[]{0x00000000, 0xFF000000}, null,
                        android.graphics.Shader.TileMode.CLAMP));
                c.drawRect(dstL, 0, w, dstH, paint);
                paint.setShader(null); paint.setXfermode(null);
                c.restoreToCount(haloLayer);
                }
            // Left veil always (contrast with or without cover/Aurora halo).
            paint.setShader(new android.graphics.LinearGradient(0, 0, w * 0.70f, 0,
                    new int[]{0xE610131D, 0x9910131D, 0x6610131D},
                    new float[]{0f, 0.55f, 1f}, android.graphics.Shader.TileMode.CLAMP));
            c.drawRect(0, 0, w * 0.70f, h, paint); paint.setShader(null);
            // Aurora ribbons (turquoise/lavender/ice, storybook sky).
            int[] ribbonCols = {0x2475D6CE, 0x1EA99ACD, 0x1A8CCBEB};
            for (int i = 0; i < ribbonCols.length; i++) {
                paint.setColor(ribbonCols[i]);
                paint.setStyle(android.graphics.Paint.Style.STROKE);
                paint.setStrokeWidth(h * (0.055f - i * 0.012f));
                paint.setStrokeCap(android.graphics.Paint.Cap.ROUND);
                android.graphics.Path rib = new android.graphics.Path();
                float y0 = h * (0.10f + i * 0.07f);
                rib.moveTo(-w * 0.05f, y0 + h * 0.10f);
                rib.cubicTo(w * 0.30f, y0 - h * 0.08f, w * 0.62f, y0 + h * 0.14f,
                        w * 1.05f, y0 - h * 0.04f);
                c.drawPath(rib, paint);
            }
            paint.setStyle(android.graphics.Paint.Style.FILL);
            // Large soft moon in the gap between the columns.
            float mx = w * 0.515f, my = h * 0.14f, mr = h * 0.038f;
            paint.setShader(new android.graphics.RadialGradient(mx, my, mr * 4.6f,
                    new int[]{0x668CCBEB, 0x2A8CCBEB, 0x008CCBEB},
                    new float[]{0f, 0.45f, 1f}, android.graphics.Shader.TileMode.CLAMP));
            c.drawCircle(mx, my, mr * 4.6f, paint); paint.setShader(null);
            paint.setColor(0xFFEDF4FC); c.drawCircle(mx, my, mr, paint);
            paint.setColor(0xFFD6E2F2);
            c.drawCircle(mx - mr * 0.34f, my - mr * 0.16f, mr * 0.20f, paint);
            c.drawCircle(mx + mr * 0.30f, my + mr * 0.38f, mr * 0.14f, paint);
            c.drawCircle(mx + mr * 0.46f, my - mr * 0.42f, mr * 0.11f, paint);
            paint.setColor(0x33A99ACD);
            c.drawCircle(mx - mr * 0.55f, my + mr * 0.30f, mr * 0.72f, paint);
            paint.setStyle(android.graphics.Paint.Style.STROKE);
            paint.setStrokeWidth(1.1f * dp);
            paint.setColor(0x448CCBEB); c.drawCircle(mx, my, mr * 1.28f, paint);
            paint.setColor(0x2EA99ACD); c.drawCircle(mx, my, mr * 1.55f, paint);
            paint.setStyle(android.graphics.Paint.Style.FILL);
            // Stars + paper grain.
            long seed = 0x5841140DL;
            for (int i = 0; i < 260; i++) {
                seed = seed * 6364136223846793005L + 1442695040888963407L;
                float x = ((seed >>> 33) % 10000) / 10000f * w;
                seed = seed * 6364136223846793005L + 1442695040888963407L;
                float y = ((seed >>> 33) % 10000) / 10000f * h * 0.70f;
                int alpha = 50 + (int) ((seed >>> 20) % 170);
                paint.setColor((alpha << 24) | 0xDCE8F5);
                c.drawCircle(x, y, ((i % 17 == 0) ? 1.5f : 0.8f) * dp, paint);
            }
            // Companion orb: turquoise core, halo, faint ring, sparkles.
            float ox = w * 0.515f, oy = h * 0.80f, orr = 9f * dp;
            paint.setShader(new android.graphics.RadialGradient(ox, oy, orr * 4.2f,
                    new int[]{0xBB75D6CE, 0x3375D6CE, 0x0075D6CE},
                    new float[]{0f, 0.4f, 1f}, android.graphics.Shader.TileMode.CLAMP));
            c.drawCircle(ox, oy, orr * 4.2f, paint); paint.setShader(null);
            paint.setStyle(android.graphics.Paint.Style.STROKE);
            paint.setStrokeWidth(1.2f * dp); paint.setColor(0x668CCBEB);
            c.drawCircle(ox, oy, orr * 1.9f, paint);
            paint.setStyle(android.graphics.Paint.Style.FILL);
            paint.setColor(0xFF75D6CE); c.drawCircle(ox, oy, orr, paint);
            paint.setColor(0xFFDFFFF8); c.drawCircle(ox, oy, orr * 0.62f, paint);
            paint.setColor(0xFFF2FFFC); c.drawCircle(ox - orr * 0.25f, oy - orr * 0.25f, orr * 0.34f, paint);
            // Layered hills + pines + fog between layers.
            drawLayer(c, w, h, dp, 0.62f, 0xFF22315A, 30, 0.17f, 0x2E8CCBEB);
            drawLayer(c, w, h, dp, 0.74f, 0xFF16213E, 23, 0.25f, 0x24A99ACD);
            drawLayer(c, w, h, dp, 0.87f, 0xFF0A0F1E, 16, 0.36f, 0x00000000);
            // Fireflies.
            seed = 0xC01DL;
            for (int i = 0; i < 52; i++) {
                seed = seed * 6364136223846793005L + 1442695040888963407L;
                float x = ((seed >>> 33) % 10000) / 10000f * w;
                seed = seed * 6364136223846793005L + 1442695040888963407L;
                float y = h * (0.52f + ((seed >>> 33) % 10000) / 10000f * 0.44f);
                float r = 7f * dp;
                paint.setShader(new android.graphics.RadialGradient(x, y, r,
                        new int[]{0xAA75D6CE, 0x0075D6CE}, new float[]{0f, 1f},
                        android.graphics.Shader.TileMode.CLAMP));
                c.drawCircle(x, y, r, paint);
            }
            paint.setShader(null);
            // Vignette.
            paint.setShader(new android.graphics.RadialGradient(w / 2f, h / 2f,
                    Math.max(w, h) * 0.78f,
                    new int[]{0x00000000, 0x00000000, 0x66070B16},
                    new float[]{0f, 0.62f, 1f}, android.graphics.Shader.TileMode.CLAMP));
            c.drawRect(0, 0, w, h, paint); paint.setShader(null);
        }

        private void drawLayer(android.graphics.Canvas c, int w, int h, float dp,
                float baseFrac, int color, int count, float heightFrac, int fogColor) {
            float base = h * baseFrac;
            paint.setColor(color);
            android.graphics.Path hill = new android.graphics.Path();
            hill.moveTo(0, base);
            hill.cubicTo(w * 0.25f, base - h * 0.045f, w * 0.45f, base + h * 0.03f, w * 0.68f, base - h * 0.02f);
            hill.cubicTo(w * 0.85f, base - h * 0.05f, w * 0.95f, base + h * 0.01f, w, base - h * 0.015f);
            hill.lineTo(w, h); hill.lineTo(0, h); hill.close();
            c.drawPath(hill, paint);
            long seed = 0x9E3779B9L + count;
            android.graphics.Path tree = new android.graphics.Path();
            for (int i = 0; i < count; i++) {
                seed = seed * 6364136223846793005L + 1442695040888963407L;
                float jitter = ((seed >>> 33) % 1000) / 1000f;
                float cx = (i + 0.5f) * w / count + (jitter - 0.5f) * w / count * 0.7f;
                float th = h * heightFrac * (0.72f + jitter * 0.55f);
                float tw = th * 0.36f;
                tree.reset();
                tree.moveTo(cx, base - th);
                tree.quadTo(cx + tw * 0.42f, base - th * 0.62f, cx + tw * 0.62f, base - th * 0.52f);
                tree.lineTo(cx + tw * 0.30f, base - th * 0.52f);
                tree.quadTo(cx + tw * 0.72f, base - th * 0.24f, cx + tw, base + 2f * dp);
                tree.lineTo(cx - tw, base + 2f * dp);
                tree.quadTo(cx - tw * 0.72f, base - th * 0.24f, cx - tw * 0.30f, base - th * 0.52f);
                tree.lineTo(cx - tw * 0.62f, base - th * 0.52f);
                tree.quadTo(cx - tw * 0.42f, base - th * 0.62f, cx, base - th);
                tree.close(); c.drawPath(tree, paint);
            }
            if (fogColor != 0) {
                paint.setShader(new android.graphics.LinearGradient(0, base - h * 0.05f, 0, base + h * 0.10f,
                        new int[]{0x00000000, fogColor, 0x00000000},
                        new float[]{0f, 0.55f, 1f}, android.graphics.Shader.TileMode.CLAMP));
                c.drawRect(0, base - h * 0.05f, w, base + h * 0.10f, paint);
                paint.setShader(null);
            }
        }
    }

    /** Hide system bars (immersive sticky); insets still pad the content. */
    private void applyImmersive() {
        try {
        if (Build.VERSION.SDK_INT >= 28) {
            if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
            WindowManager.LayoutParams lp = getWindow().getAttributes();
            lp.layoutInDisplayCutoutMode = Build.VERSION.SDK_INT >= 30
                    ? WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
                    : WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            getWindow().setAttributes(lp);
        }
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController c = getWindow().getInsetsController();
            if (c != null) {
                c.hide(WindowInsets.Type.systemBars());
                c.setSystemBarsBehavior(
                        WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(
                    View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                    | View.SYSTEM_UI_FLAG_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        }
        } catch (Throwable e) {
            Log.w("SetupActivity", "applyImmersive failed", e);
        }
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) { applyImmersive();
            if (pendingRebuild && launcherBuilt && !dialogOpen && !GraphicsDialog.isShowing()
                    && !LogsDialog.isShowing() && !com.rexauto.port.gamepad.PadSettingsDialog.isShowing())
                ui.post(() -> { if (pendingRebuild && !dialogOpen) { pendingRebuild=false; buildLauncherScreen(); } });
        }
    }

    /** DLC n/7 dots + summary, MD5 off UI; tap summary for names. */
    private void refreshDlcStatus() {
        // R32: never hash a mid-operation state and paint it as truth.
        if (sImportRunning) { sDlcRefreshPending = true; return; }
        if (sDlcRefreshing) { sDlcRefreshPending = true; return; }
        sDlcRefreshing = true; sDlcRefreshPending = false;
        final Context appCtx = getApplicationContext();
        final int gen = ++sDlcGeneration;
        final int stateAtStart = sStateVersion;
        Thread _thr_dlc_status = new Thread(() -> {
            String summary, names, dots; boolean complete = false;
            try {
                StringBuilder sb = new StringBuilder(); StringBuilder db = new StringBuilder();
                DlcAssets.Snap snap = DlcAssets.snapshot(appCtx); // R32 one pass
                int n = snap.presentCount;
                java.util.List<DlcAssets.Info> infos = DlcAssets.infos();
                for (int i = 0; i < infos.size(); i++) {
                    boolean ok = snap.present[i];
                    db.append(ok ? "\u25CF " : "\u25CB ");
                    boolean nat = snap.nativeInstalled[i];
                    sb.append(appCtx.getString(nat ? R.string.dlc_installed : ok ? R.string.dlc_prepared_item : R.string.dlc_missing, infos.get(i).name)).append("\n");
                }
                complete = n == 7;
                summary = appCtx.getString(R.string.dlc_title, n);
                names = sb.toString().trim(); dots = db.toString().trim();
            } catch (Throwable e) {
                Log.w("SetupActivity", "refreshDlcStatus failed", e);
                summary = appCtx.getString(R.string.dlc_check_failed); names = ""; dots = "";
            }
            sDlcRefreshing = false;
            final String fS = summary, fN = names, fD = dots; final boolean fC = complete;
            SetupActivity cur = sUi == null ? null : sUi.get();
            (cur != null ? cur.ui : ui).post(() -> {
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a == null || a.isFinishing() || a.isDestroyed()) return;
                // R32: stale generation/state discarded, never painted.
                if (gen != sDlcGeneration || stateAtStart != sStateVersion || sImportRunning) {
                    sDlcRefreshPending = false; a.refreshDlcStatus(); return;
                }
                if (sDlcRefreshPending) { sDlcRefreshPending = false; a.refreshDlcStatus(); return; }
                if (a.dlcStatus == null) return;
                a.dlcStatus.setText(fS); a.dlcNamesText = fN;
                a.dlcStatus.setContentDescription(fS + ". "
                        + a.getString(fN.isEmpty() ? R.string.dlc_retry_hint : R.string.dlc_list_hint));
                a.dlcStatus.setTextColor(fD.isEmpty() ? COL_ERROR : COL_SILVER);
                if (a.dlcDots != null) { a.dlcDots.setText(fD); a.dlcDots.setTextColor(fC ? COL_TURQUOISE : COL_LAVENDER); }
            });
        }, "dlc-status"); if (!tryStart(_thr_dlc_status)) { sDlcRefreshing = false; if (dlcStatus != null) dlcStatus.setText(R.string.dlc_check_failed); }
    }

    /** Boton secundario: superficie oscura, borde azul lavanda, texto plata. */
    private Button button(LinearLayout parent, int text, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(text);
        b.setTextSize(16);
        b.setTextColor(disabledAware(COL_SILVER));
        b.setAllCaps(false);
        b.setBackgroundResource(R.drawable.btn_secondary);
        b.setMinHeight((int) (48 * getResources().getDisplayMetrics().density));
        b.setOnClickListener(l);
        allButtons.add(b);
        float dp = getResources().getDisplayMetrics().density;
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = (int) (4 * dp);
        lp.bottomMargin = (int) (4 * dp);
        b.setLayoutParams(lp);
        parent.addView(b);
        return b;
    }

    private void launchPicker(Intent i, int req) {
        if (pickerOpen) return;
        pickerOpen = true; sPickerReq = req; sPickerOwner = new WeakReference<>(this);
        try { startActivityForResult(i, req); }
        catch (Throwable e) {
            pickerOpen = false; sPickerReq = 0;
            if (status != null) { status.setText(R.string.err_no_picker); status.setTextColor(COL_ERROR); }
            Log.w("SetupActivity", "picker unavailable", e);
        }
    }

    // --- input pickers ------------------------------------------------------
    private void pickFile() {
        // (Hunt v1.4.6 ronda 4, A4-R4-02.) Disabled buttons were the only
        // guard, and a fresh instance after Back has them enabled: refuse
        // while any import runs, in this instance or another one.
        if (!canMutate(true) || pickerOpen) return;
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/octet-stream", "application/x-iso9660-image", "*/*"});
        launchPicker(i, REQ_PICK_FILE);
    }

    private void pickFolder() {
        // (Hunt v1.4.6 ronda 4, A4-R4-02.) Same guard as pickFile().
        if (!canMutate(true) || pickerOpen) return;
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        launchPicker(i, REQ_PICK_TREE);
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req == GraphicsDialog.REQ_PICK_DRIVER) {
            GraphicsDialog.onDriverPickerClosed();
            if (res == RESULT_OK && data != null) GraphicsDialog.onDriverPicked(this, data);
            return;
        }
        if (!pickerOpen || sPickerReq != req) return;
        pickerOpen = false; sPickerReq = 0;
        if (res != RESULT_OK || data == null) {
            // R37: picker restored after process death skipped adoption;
            // cancelling must adopt before JUGAR can appear over an
            // interrupted delete / unpromoted staging.
            if (sAdoptionPending) { sAdoptionPending = false; continueStart(); }
            return;
        }
        if (sAdoptionPending) {
            // R39: picker restored after process death: importing now
            // would skip adoption (interrupted delete/staging). Discard
            // honestly, adopt, and let the user pick again.
            sAdoptionPending = false;
            noteResult(getString(R.string.picker_adopt_first), true);
            continueStart();
            return;
        }
        if (req == REQ_DLC_FILES) {
            if (busy || sImportRunning || gameAlive()) { noteResult(getString(R.string.picker_discarded), true); if (status != null) status.setText(R.string.picker_discarded); return; }
            List<String[]> docs = new ArrayList<>();
            ClipData clip = data.getClipData();
            if (clip != null) {
                for (int i = 0; i < Math.min(clip.getItemCount(), 64); i++) {
                    Uri u = clip.getItemAt(i).getUri();
                    // R9: displayName() is a blocking SAF query; doing it
                    // here froze the UI (ANR) before any cancel existed.
                    // Empty name is resolved in the import worker.
                    if (u != null) docs.add(new String[]{"", u.toString()});
                }
            } else if (data.getData() != null) {
                docs.add(new String[]{"", data.getData().toString()});
            }
            if (clip != null && clip.getItemCount() > 64)
                noteResult("Solo se revisan los primeros 64 archivos elegidos.", true); // R30
            if (!docs.isEmpty()) importDlcs(docs, null, false, -1,
                        clip != null && clip.getItemCount() > 64 ? "Solo se revisan los primeros 64 archivos elegidos." : null);
            return;
        }
        if (data.getData() == null) return;
        if (req == REQ_DLC_TREE) {
            if (busy || sImportRunning || gameAlive()) { noteResult(getString(R.string.picker_discarded), true); if (status != null) status.setText(R.string.picker_discarded); return; }
            Uri tree = data.getData();
            List<String[]> docs = new ArrayList<>();
            int gen = acquireOp(OP_SCAN);
            if (gen < 0) return;
            setBusy(true);
            final Context appCtx = getApplicationContext();
            Thread _thr_dlc_scan = new Thread(() -> {
                String scanError = null;
                try {
                    collectTreeFiles(appCtx.getContentResolver(), tree,
                            DocumentsContract.getTreeDocumentId(tree), 0, docs);
                } catch (ImportCancelled e) {
                    scanError = "cancelled";
                } catch (Exception e) {
                    if (sCancelRequested.get()) scanError = "cancelled";
                    else {
                        Log.w("SetupActivity", "dlc scan failed", e);
                        scanError = e.getMessage() == null ? e.toString() : e.getMessage();
                    }
                }
                final boolean truncatedScan = lastCollectTruncated; // R31 capture before release
                final boolean cancelledScan = sCancelRequested.get();
                final String err = scanError != null ? scanError
                        : truncatedScan ? "escaneo parcial" : null;
                // R34: keep guard across scan->import; only release
                // when no import will follow.
                // R35: honour transition failure; never import unguarded.
                final boolean willImport = !cancelledScan && !"cancelled".equals(err)
                        && transitionOp(gen, OP_DLC); // R38 partial scan still guarded
                if (!willImport) releaseOp(gen);
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a == null) {
                    if (willImport) releaseOp(gen);
                    if ("cancelled".equals(err))
                        noteResult(appCtx.getString(R.string.import_cancelled), false);
                    else if (err != null)
                        noteResult(appCtx.getString(R.string.dlc_scan_partial, err), true);
                    else noteResult(appCtx.getString(R.string.picker_discarded), true);
                    return;
                }
                a.ui.post(() -> {
                    if (a.isFinishing() || a.isDestroyed()) {
                        if (willImport) { releaseOp(gen);
                            noteResult(appCtx.getString(R.string.picker_discarded), true); }
                        return;
                    }
                    a.setBusy(false);
                    if ("cancelled".equals(err)) {
                        noteResult(appCtx.getString(R.string.import_cancelled), false);
                        a.buildLauncherScreen();
                    } else {
                        if (err != null && a.status != null) {
                            a.status.setTextColor(COL_ERROR);
                            a.status.setText(appCtx.getString(R.string.dlc_scan_partial, err));
                        }
                        if (cancelledScan || "cancelled".equals(err)) { noteResult(appCtx.getString(R.string.import_cancelled), false); a.buildLauncherScreen(); }
                    else if (willImport) a.importDlcs(docs, tree, true, gen,
                            err != null ? appCtx.getString(R.string.dlc_scan_partial, err) : null);
                        else { noteResult(appCtx.getString(R.string.op_running), true); a.buildLauncherScreen(); }
                    }
                });
            }, "dlc-scan"); if (!tryStart(_thr_dlc_scan, gen)) { releaseOp(gen); setBusy(false);  noteResult(getString(R.string.err_generic), true); if (status != null) { status.setTextColor(COL_ERROR); status.setText(R.string.err_generic); } }
            return;
        }
        // (Hunt v1.4.6 ronda 4, A4-R4-02.) The picker result can arrive
        // after Back + relaunch started another import: the buttons are
        // gone in the new instance, but this callback is not — check the
        // guard here too, not just in the pickers.
        if (busy || sImportRunning || gameAlive()) { noteResult(getString(R.string.picker_discarded), true); if (status != null) status.setText(R.string.picker_discarded); return; }
        Uri uri = data.getData();
        if (req == REQ_PICK_FILE) importFile(uri);
        else if (req == REQ_PICK_TREE) importTree(uri);
    }

    private void setBusy(boolean b) {
        busy = b;
        for (Button btn : allButtons) btn.setEnabled(!b || alwaysButtons.contains(btn));
        if (progress != null) {
            progress.setVisibility(b ? View.VISIBLE : View.GONE);
            progress.setIndeterminate(true);
        }
        // R12: busy column must not push JUGAR/Cancelar under fold.
        if (taglineRef != null) taglineRef.setVisibility(b ? View.GONE : View.VISIBLE);
        if (dividerRef != null) dividerRef.setVisibility(b ? View.GONE : View.VISIBLE);
        if (helpRef != null) helpRef.setVisibility(b ? View.GONE : View.VISIBLE);
        if (dlcStatus != null) { dlcStatus.setAlpha(b ? 0.6f : 1f); dlcStatus.setEnabled(!b); dlcStatus.setFocusable(!b); }
        if (b && cancelBtn != null) cancelBtn.post(() -> {
            if (busy && cancelBtn.getVisibility() == View.VISIBLE) cancelBtn.requestFocus();
        });
        updateCancelButton();
        if (b) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    // (Caza ronda 7, A4-R7-04.) The progress posts below run from the
    // import worker threads, which no longer hold the activity (see
    // importFile()/importTree()): the runnable re-checks liveness on the
    // UI thread before touching a view, so a post that lands after the
    // activity died is dropped instead of poking dead views.
    private void post(String s) {
        touchOp(); sOpStatus = s;
        SetupActivity a = sUi == null ? null : sUi.get();
        if (a == null) a = this;
        final SetupActivity target = a;
        target.ui.post(() -> {
            if (target.isFinishing() || target.isDestroyed() || target.status == null) return;
            target.status.setTextColor(COL_LAVENDER); target.status.setText(s);
            target.updateCancelButton();
        });
    }

    private long lastProgressPost;
    private void postProgress(String s, long done, long total) {
        touchOp();
        String text = total > 0 ? String.format(Locale.US,
                "%s  %d%%  %d / %d MB", s, done * 100 / total, done >> 20, total >> 20) : s;
        sOpStatus = text;
        long now = System.currentTimeMillis();
        if (now - lastProgressPost < 200 && done < total) return;
        lastProgressPost = now;
        SetupActivity a = sUi == null ? null : sUi.get();
        if (a == null) a = this;
        final SetupActivity target = a;
        target.ui.post(() -> {
            if (target.isFinishing() || target.isDestroyed()
                    || target.status == null || target.progress == null) return;
            target.progress.setIndeterminate(total <= 0);
            if (total > 0) target.progress.setProgress((int) (done * 1000 / total));
            target.status.setTextColor(COL_LAVENDER);
            target.status.setText(text);
            target.updateCancelButton();
        });
    }

    // --- DLC pickers --------------------------------------------------------
    private void pickDlcFiles() {
        if (!canMutate() || pickerOpen) return;
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        launchPicker(i, REQ_DLC_FILES);
    }

    private void pickDlcFolder() {
        if (!canMutate() || pickerOpen) return;
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        launchPicker(i, REQ_DLC_TREE);
    }

    private void showRemoveDlcDialog() {
        if (!canMutate(true) || dialogOpen) return;
        int scanGen = acquireOp(OP_SCAN);
        if (scanGen < 0) return;
        setBusy(true);
        if (status != null) status.setText(R.string.dlc_checking);
        updateCancelButton();
        final Context appCtx = getApplicationContext();
        try { Thread _thr_dlc_list = new Thread(() -> {
            List<DlcAssets.Info> installed = new ArrayList<>();
            List<String> unknown = new ArrayList<>();
            boolean cancelled = false;
            try {
                for (DlcAssets.Info info : DlcAssets.infos()) {
                    checkCancelled();
                    if (DlcAssets.isRemovable(appCtx, info.contentId)) installed.add(info);
                }
                checkCancelled();
                unknown.addAll(DlcAssets.unknownPresentIds(appCtx));
            } catch (ImportCancelled e) {
                cancelled = true;
            } catch (Throwable e) {
                Log.w("SetupActivity", "dlc list failed", e);
            }
            releaseOp(scanGen);
            final boolean fCancelled = cancelled;
            final List<String> fUnknown = unknown;
            // R9: completion posted to the dead starter left the new
            // launcher busy forever. If we died, the live instance
            // rescans (local FS, cheap) and shows the list itself.
            SetupActivity live = sUi == null ? null : sUi.get();
            if (live != null && live != SetupActivity.this
                    && !live.isFinishing() && !live.isDestroyed()) {
                if (fCancelled) {
                    noteResult(appCtx.getString(R.string.import_cancelled), false);
                    live.ui.post(() -> { live.setBusy(false); live.buildLauncherScreen(); });
                } else {
                    live.ui.post(() -> { live.setBusy(false); live.showRemoveDlcDialog(); });
                }
                return;
            }
            if (live == null) {
                if (fCancelled) noteResult(appCtx.getString(R.string.import_cancelled), false);
                return;
            }
            ui.post(() -> {
                setBusy(false); updateCancelButton();
                if (isFinishing() || isDestroyed()) { dialogOpen = false; return; }
                if (fCancelled) {
                    dialogOpen = false;
                    noteResult(getString(R.string.import_cancelled), false);
                    buildLauncherScreen(); return;
                }
                dialogOpen = true; sDialogOwner = new WeakReference<>(this);
                if (installed.isEmpty() && fUnknown.isEmpty()) {
                    dialogOpen = false;
                    if (status != null) status.setText(R.string.dlc_none_installed);
                    return;
                }
                boolean[] confirmShown = {false, false};
                String[] names = new String[installed.size() + fUnknown.size()];
                for (int i = 0; i < installed.size(); i++) names[i] = installed.get(i).name;
                for (int i = 0; i < fUnknown.size(); i++)
                    names[installed.size() + i] = getString(R.string.dlc_unknown,
                            fUnknown.get(i).substring(0, 8));
                AlertDialog dlg = DialogPad.builder(this, R.style.AppDialogTheme)
                        .setTitle(R.string.dlc_remove)
                        .setItems(names, (d, w) -> {
                            if (w >= installed.size()) {
                                // R9: unknown DLC skipped the first
                                // confirmation; advanced_warning promises
                                // two for every deletion.
                                String id = fUnknown.get(w - installed.size());
                                String label = getString(R.string.dlc_unknown, id.substring(0, 8));
                                confirmShown[0] = true;
                                AlertDialog firstU = DialogPad.builder(this, R.style.AppDialogTheme)
                                        .setMessage(getString(R.string.dlc_remove_confirm, label))
                                        .setPositiveButton(R.string.continue_label, (dd, ww) -> {
                                            confirmShown[1] = true;
                                            showDestructiveSecond(
                                                    getString(R.string.dlc_remove_confirm2, label),
                                                    R.string.remove_yes,
                                                    () -> removeDlcIdUnderOp(appCtx, id));
                                        })
                                        .setNegativeButton(android.R.string.cancel, null)
                                        .setOnDismissListener(dd -> {
                                            if (currentDialog == dd && !confirmShown[1]) {
                                                currentDialog = null; dialogOpen = false;
                                            }
                                        })
                                        .create();
                                currentDialog = firstU;
                                firstU.setOnShowListener(x ->
                                        firstU.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus());
                                firstU.show();
                                return;
                            }
                            DlcAssets.Info info = installed.get(w);
                            confirmShown[0] = true;
                            AlertDialog first = DialogPad.builder(this, R.style.AppDialogTheme)
                                    .setMessage(getString(R.string.dlc_remove_confirm, info.name))
                                    .setPositiveButton(R.string.continue_label, (dd, ww) -> {
                                        confirmShown[1] = true;
                                        // dialogOpen stays true through the chain.
                                        showDestructiveSecond(
                                                getString(R.string.dlc_remove_confirm2, info.name),
                                                R.string.remove_yes,
                                                () -> removeDlcUnderOp(appCtx, info));
                                    })
                                    .setNegativeButton(android.R.string.cancel, null)
                                    .setOnDismissListener(dd -> {
                                        if (currentDialog == dd && !confirmShown[1]) {
                                            currentDialog = null; dialogOpen = false;
                                        }
                                    })
                                    .create();
                            currentDialog = first;
                            first.setOnShowListener(x ->
                                    first.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus());
                            first.show();
                        })
                        .setNegativeButton(android.R.string.cancel, null)
                        .setOnDismissListener(d -> { if (!confirmShown[0]) { currentDialog = null; dialogOpen = false; } })
                        .create();
                currentDialog = dlg;
                dlg.show();
            });
        }, "dlc-list"); if (!tryStart(_thr_dlc_list, scanGen)) { releaseOp(scanGen); setBusy(false); }
        } catch (Throwable e) {
            releaseOp(scanGen); dialogOpen = false; setBusy(false);
        }
    }

    private void removeDlcUnderOp(Context appCtx, DlcAssets.Info info) {
        // R37: never silent after two confirmations.
        if (!canMutate(true)) { noteResult(getString(R.string.op_running), true); if (status != null) status.setText(R.string.op_running); return; }
        int gen = acquireOp(OP_REMOVE);
        if (gen < 0) { noteResult(getString(R.string.op_running), true); if (status != null) status.setText(R.string.op_running); return; }
        setBusy(true);
        if (status != null) status.setText(R.string.dlc_removing);
        Thread _thr_dlc_remove = new Thread(() -> {
            boolean ok;
            int n;
            try {
                ok = DlcAssets.remove(appCtx, info);
                n = 0; for (DlcAssets.Info i : DlcAssets.infos()) if (DlcAssets.isPresent(appCtx, i)) n++;
            } catch (Throwable e) {
                ok = false; n = -1;
            }
            final boolean done = ok; final int count = n;
            // R9: completion must survive Activity destruction; posting
            // to the dead instance left the new launcher busy forever.
            noteResult(done ? appCtx.getString(R.string.dlc_removed, info.name, count)
                    : appCtx.getString(R.string.err_generic), !done);
            releaseOp(gen); // R36 publish before release
            SetupActivity a = sUi == null ? null : sUi.get();
            if (a != null) a.ui.post(() -> {
                if (a.isFinishing() || a.isDestroyed()) return;
                a.setBusy(false);
                a.buildLauncherScreen();
            });
        }, "dlc-remove"); if (!tryStart(_thr_dlc_remove, gen)) { releaseOp(gen); setBusy(false); noteResult(getString(R.string.err_generic), true); if (status != null) status.setText(R.string.err_generic); }
    }

    private void removeDlcIdUnderOp(Context appCtx, String contentId) {
        if (!canMutate(true)) { noteResult(getString(R.string.op_running), true); if (status != null) status.setText(R.string.op_running); return; }
        int gen = acquireOp(OP_REMOVE);
        if (gen < 0) { noteResult(getString(R.string.op_running), true); if (status != null) status.setText(R.string.op_running); return; }
        setBusy(true);
        Thread t = new Thread(() -> {
            boolean ok; int count;
            try {
                ok = DlcAssets.removeByContentId(appCtx, contentId);
                count = DlcAssets.presentCount(appCtx);
            } catch (Throwable e) { ok = false; count = -1; }
            final boolean done = ok; final int fCount = count;
            noteResult(done ? appCtx.getString(R.string.dlc_removed,
                            appCtx.getString(R.string.dlc_unknown, contentId.substring(0, 8)),
                            Math.max(0, fCount))
                    : appCtx.getString(R.string.err_generic), !done);
            releaseOp(gen); // R36 publish before release
            SetupActivity a = sUi == null ? null : sUi.get();
            if (a != null) a.ui.post(() -> {
                if (a.isFinishing() || a.isDestroyed()) return;
                a.setBusy(false);
                a.buildLauncherScreen();
            });
        }, "dlc-remove-unknown");
        if (!tryStart(t, gen)) { releaseOp(gen); setBusy(false); if (status != null) status.setText(R.string.err_generic); } // R29
    }

    /** Install every verified DLC found in {@code docs} (name -> document).
     * Each package is checked before copying: STFS magic, Title ID,
     * Content ID in the known table, then MD5 of the copied tmp file
     * before the rename into data/dlc/<content_id>. Returns human
     * messages, one per outcome that matters; unknown files in a folder
     * scan are skipped silently only when {@code quietUnknown} is set
     * (folder scans contain the game, nxeart and other files).
     */
    /** R42: a .dlc-cancelled left by an earlier game-import cancel
     *  must be swept before new DLC work in the same process, or a
     *  later death makes adoption delete the new verified .tmp. */
    private static void sweepStaleDlcCancelled(Context appCtx) {
        File dir = DlcAssets.dlcDir(appCtx);
        File marker = new File(dir, ".dlc-cancelled");
        if (!marker.exists()) return;
        File[] kids = dir.listFiles();
        boolean cleaned = kids != null || !dir.exists();
        if (kids != null) for (File k : kids) {
            String low = k.getName().toLowerCase(Locale.US);
            if (low.endsWith(".tmp") || low.endsWith(".prev")
                    || low.endsWith(".part") || low.contains(".spool"))
                cleaned = deleteTreeOk(k) && cleaned;
        }
        if (cleaned) marker.delete();
    }

    private static List<String> installDlcs(Context appCtx, ContentResolver cr,
            List<String[]> docs, Uri tree, boolean quietUnknown,
            Consumer<String> poster) {
        sweepStaleDlcCancelled(appCtx); // R42 before any new staging
        List<String> messages = new ArrayList<>();
        java.util.Set<String> seenDlc = new java.util.HashSet<>();
        int installed = DlcAssets.presentCount(appCtx);
        for (String[] doc : docs) {
            checkCancelled(); touchOp(); // R40 Binder opens are progress
            String name = doc[0];
            // R17: extracted game files are never DLC packages; do
            // not Binder-open GB .ipk/default.xex during folder scan.
            if (name != null && (name.toLowerCase(Locale.US).endsWith(".ipk")
                    || name.equalsIgnoreCase("default.xex")
                    || name.equalsIgnoreCase("nxeart")
                    || name.toLowerCase(Locale.US).matches(".*\\.(mp4|mkv|avi|wmv|mp3|wav|ogg|png|jpg|jpeg|webp|zip|7z|iso)$"))) {
                // R41: folder scans stay quiet; an explicit pick is told.
                if (!quietUnknown) messages.add(appCtx.getString(R.string.dlc_not_dlc, name));
                continue;
            } // R40 never spool obvious non-DLC
            File spool = null;
            boolean[] knownDlc = {false};
            try {
                Uri uri = tree != null
                        ? DocumentsContract.buildDocumentUriUsingTree(tree, doc[1])
                        : Uri.parse(doc[1]);
                if (name == null || name.isEmpty()) name = displayName(cr, uri);
                java.nio.ByteBuffer hdr;
                try (android.os.ParcelFileDescriptor pfd = cr.openFileDescriptor(uri, "r", SetupActivity.opSignal())) {
                    if (pfd == null) {
                        if (!quietUnknown) messages.add(appCtx.getString(R.string.dlc_io_failed, name));
                        continue;
                    }
                    try (java.nio.channels.FileChannel ch =
                            new java.io.FileInputStream(pfd.getFileDescriptor()).getChannel()) {
                        hdr = StfsExtractor.readHeader(ch);
                        // R18: pipe provider (size 0 fd) is not
                        // "not DLC" and must not vanish silently in
                        // folder scans.
                        if (hdr == null && ch.size() == 0) {
                            // R19 spool pipe DLC: sequential copy cap
                            // 64MiB, incremental space, MD5 later.
                            File sdir = DlcAssets.dlcDir(appCtx);
                            if (!sdir.isDirectory() && !sdir.mkdirs()) throw new java.io.IOException("mkdir");
                            spool = new File(sdir, "spool-" + java.util.UUID.randomUUID() + ".tmp");
                            try (InputStream sin = SafPollInputStream.open(cr, uri);
                                 OutputStream sout = new FileOutputStream(spool)) {
                                byte[] buf = new byte[65536]; int n; long copied = 0;
                                while ((n = sin.read(buf)) != -1) {
                                    checkCancelled(); touchOp(); copied += n;
                                    if (copied > 64L*1024*1024) throw new java.io.IOException("DLC too large");
                                    if ((copied & 0x3FFFFF) < 65536) requireFreeSpace(sdir, 0, 16L<<20);
                                    sout.write(buf,0,n);
                                }
                            }
                            try (java.nio.channels.FileChannel sch = new java.io.FileInputStream(spool).getChannel()) {
                                hdr = StfsExtractor.readHeader(sch);
                            }
                        }
                    }
                }
                if (hdr == null || StfsExtractor.contentType(hdr) != StfsExtractor.CONTENT_DLC
                        || !StfsExtractor.titleId(hdr).equalsIgnoreCase(BuildConfig.TITLE_ID)) {
                    if (spool != null) spool.delete();
                    if (!quietUnknown) messages.add(appCtx.getString(R.string.dlc_not_dlc, name));
                    continue;
                }
                DlcAssets.Info info = DlcAssets.infoForContentId(StfsExtractor.contentId(hdr));
                if (info != null) knownDlc[0] = true; // R25 errors after ID never quiet
                if (info != null && seenDlc.contains(info.contentId)) { if (spool != null) spool.delete(); continue; }
                if (info == null) {
                    if (spool != null) spool.delete();
                    if (!quietUnknown) messages.add(appCtx.getString(R.string.dlc_not_dlc, name));
                    continue;
                }
                if (DlcAssets.isInstalled(appCtx, info)) {
                    boolean wasRemoved = DlcAssets.isRemoved(appCtx, info.contentId);
                    if (!DlcAssets.clearRemoved(appCtx, info.contentId)) {
                        messages.add(appCtx.getString(R.string.err_generic));
                        if (spool != null) spool.delete(); // R29
                        continue;
                    }
                    if (wasRemoved) { sDlcInstalledThisOp++; installed = DlcAssets.presentCount(appCtx); }
                    seenDlc.add(info.contentId);
                    messages.add(appCtx.getString(wasRemoved ? R.string.dlc_ok : R.string.dlc_already, info.name, installed));
                    if (spool != null) spool.delete();
                    continue;
                }
                long pickedSize = pickedFileSize(cr, uri);
                if (pickedSize > 64L * 1024 * 1024) { if (spool != null) spool.delete();
                    messages.add(appCtx.getString(R.string.dlc_io_failed, name));
                    continue;
                }
                File dir = DlcAssets.dlcDir(appCtx);
                if (!dir.isDirectory() && !dir.mkdirs()) throw new java.io.IOException("mkdir " + dir);
                // R42: spool already occupies pickedSize on disk; tmp
                // is the spool itself, so only the margin is new.
                requireFreeSpace(dir, spool != null ? 0
                        : pickedSize > 0 ? pickedSize : 8L * 1024 * 1024, 16L << 20);
                poster.accept(appCtx.getString(R.string.status_reading, info.name));
                File tmp = spool != null ? spool : new File(dir, info.contentId + ".tmp");
                File dest = new File(dir, info.contentId);
                boolean renamed = false; boolean tombCleared = false;
                try {
                if (spool == null) try (InputStream in = SafPollInputStream.open(cr, uri);
                     OutputStream out = new FileOutputStream(tmp)) {
                    byte[] buf = new byte[65536];
                    int n; long copied = 0; long lastPost = 0;
                    while ((n = in.read(buf)) != -1) {
                        checkCancelled(); touchOp();
                        copied += n;
                        if (copied > 64L * 1024 * 1024) throw new java.io.IOException("DLC too large");
                        out.write(buf, 0, n);
                        long now = System.currentTimeMillis();
                        if (now - lastPost > 1000) { lastPost = now;
                            poster.accept(appCtx.getString(R.string.status_reading, info.name)
                                    + " " + (copied >> 20) + " MB"); }
                    }
                }
                if (!info.md5.equals(DlcAssets.md5HexCancellable(tmp))) {
                    messages.add(appCtx.getString(R.string.dlc_md5_bad, name, info.name));
                    continue;
                }
                checkCancelled();
                try (java.io.FileOutputStream syncOut = new java.io.FileOutputStream(tmp, true)) {
                    syncOut.getFD().sync(); // R40 power loss must not corrupt dest
                }
                // R11: corrupt staged package must not block its own
                // repair, but process death between delete and rename
                // lost the DLC: park dest as .prev, restore on failure.
                File prev = new File(dest.getParentFile(), dest.getName() + ".prev");
                if (prev.exists()) prev.delete();
                boolean parked = dest.exists() && dest.renameTo(prev);
                if (dest.exists()) {
                    messages.add(appCtx.getString(R.string.err_generic));
                    continue;
                }
                if (!tmp.renameTo(dest)) {
                    if (parked) prev.renameTo(dest);
                    messages.add(appCtx.getString(R.string.err_generic));
                    continue;
                }
                if (parked) prev.delete();
                renamed = true;
                tombCleared = DlcAssets.clearRemoved(appCtx, info.contentId);
                if (!tombCleared)
                    Log.w("SetupActivity", "tombstone no limpiado tras rename: " + info.contentId);
                } finally { if (!renamed) tmp.delete(); }
                seenDlc.add(info.contentId);
                if (tombCleared) { // R30: no false success
                    sDlcInstalledThisOp++; installed = DlcAssets.presentCount(appCtx);
                    messages.add(appCtx.getString(R.string.dlc_ok, info.name, installed));
                } else {
                    messages.add(appCtx.getString(R.string.dlc_io_failed, info.name));
                }
            } catch (ImportCancelled e) {
                if (spool != null) spool.delete();
                throw e;
            } catch (java.io.IOException e) {
                if (spool != null) spool.delete();
                if (sCancelRequested.get()) throw new ImportCancelled();
                if (!quietUnknown || knownDlc[0] || (e.getMessage() != null && e.getMessage().contains("espacio"))) messages.add(e.getMessage() != null && e.getMessage().contains("descárgalo")
                        ? e.getMessage() : appCtx.getString(R.string.dlc_io_failed, name));
                Log.w("SetupActivity", "DLC io " + name + ": " + e);
            } catch (Exception e) {
                if (sCancelRequested.get()) throw new ImportCancelled();
                if (!quietUnknown || knownDlc[0]) messages.add(appCtx.getString(
                        knownDlc[0] ? R.string.dlc_io_failed : R.string.dlc_not_dlc, name));
                Log.w("SetupActivity", "DLC " + name + ": " + e);
            } finally {
                if (spool != null && spool.exists()) spool.delete(); // R40 renamed spool no longer exists
            }
        }
        return messages;
    }

    /** Every file document under a picked tree, depth-bounded. */
    /** Best-effort: pull nxebg.jpg (Aurora) from the user's nxeart. */
    // docs entries are {displayName, docId} (collectTreeFiles contract).
    // commitNow=false extracts to aurora.jpg.pending; the caller commits
    // it only after the game import promotes, so a cancelled/failed
    // import never replaces the previous art.
    private static void extractAuroraArt(Context ctx, ContentResolver cr,
                                         Uri tree, List<String[]> docs, boolean commitNow) {
        if (!commitNow) new File(auroraArtFile(ctx).getParentFile(),
                "aurora.jpg.pending").delete();
        int auroraCandidates = 0; // R42 bounded candidate work
        for (String[] r : docs) {
            checkCancelled(); touchOp();
            if (r[0] == null || !r[0].equalsIgnoreCase("nxeart")) continue;
            if (++auroraCandidates > 8) break;
            try {
                Uri doc = DocumentsContract.buildDocumentUriUsingTree(tree, r[1]);
                android.os.ParcelFileDescriptor pfd = cr.openFileDescriptor(doc, "r", SetupActivity.opSignal());
                if (pfd == null) continue;
                java.nio.channels.FileChannel ch =
                        new java.io.FileInputStream(pfd.getFileDescriptor()).getChannel();
                try {
                    java.nio.ByteBuffer hdr = StfsExtractor.readHeader(ch);
                    if (hdr == null
                            || StfsExtractor.volumeType(hdr) != StfsExtractor.VOLUME_STFS
                            || StfsExtractor.contentType(hdr) != 0x00030000
                            || !BuildConfig.TITLE_ID.equalsIgnoreCase(StfsExtractor.titleId(hdr)))
                        continue;
                    File pending = new File(auroraArtFile(ctx).getParentFile(),
                            commitNow ? "aurora.jpg.new" : "aurora.jpg.pending");
                    boolean ok = new StfsExtractor.Stfs(ch, hdr)
                            .extractEntry("nxebg.jpg", pending, 4L << 20);
                    if (ok && validateAuroraJpeg(pending)) {
                        if (commitNow) commitAuroraArt(ctx, pending);
                        return;
                    }
                    pending.delete();
                } finally { ch.close(); pfd.close(); }
            } catch (ImportCancelled e) {
                throw e;
            } catch (Throwable e) {
                Log.w("SetupActivity", "aurora art candidate skipped", e);
            }
        }
    }

    private static boolean validateAuroraJpeg(File f) {
        try {
            android.graphics.BitmapFactory.Options b =
                    new android.graphics.BitmapFactory.Options();
            b.inJustDecodeBounds = true;
            android.graphics.BitmapFactory.decodeFile(f.getAbsolutePath(), b);
            if (!("image/jpeg".equals(b.outMimeType)
                    && b.outWidth >= 320 && b.outWidth <= 4096
                    && b.outHeight >= 180 && b.outHeight <= 4096
                    && (long) b.outWidth * b.outHeight <= 8388608L)) return false;
            // R24: bounds alone pass truncated JPEG; decode sampled.
            android.graphics.BitmapFactory.Options d =
                    new android.graphics.BitmapFactory.Options();
            d.inSampleSize = 4;
            android.graphics.Bitmap bmp = android.graphics.BitmapFactory
                    .decodeFile(f.getAbsolutePath(), d);
            if (bmp == null) return false;
            bmp.recycle(); return true;
        } catch (Throwable e) { return false; }
    }

    private static void commitAuroraArt(Context ctx, File pending) {
        File dest = auroraArtFile(ctx);
        File prev = new File(dest.getParentFile(), "aurora.jpg.prev");
        try {
            if (dest.exists()) { prev.delete(); if (!dest.renameTo(prev)) return; }
            if (pending.renameTo(dest)) {
                prev.delete();
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.ui.post(() -> { sCover = null; sCoverTried = false; });
                else { sCover = null; sCoverTried = false; }
            } else if (prev.exists()) {
                prev.renameTo(dest);
            }
        } catch (Throwable e) {
            Log.w("SetupActivity", "aurora art commit failed", e);
        }
    }

    private static void commitPendingAuroraArt(Context ctx) {
        File pending = new File(auroraArtFile(ctx).getParentFile(), "aurora.jpg.pending");
        if (pending.isFile()) commitAuroraArt(ctx, pending);
    }

    // R42: global retained-row budget across SAF recursion; per-level
    // 50k lists retained by ancestors could OOM before any cap fired.
    private static final ThreadLocal<int[]> sRowBudget = new ThreadLocal<>();
    private static void rowBudgetBegin(int depth) {
        if (depth == 0 || sRowBudget.get() == null) sRowBudget.set(new int[1]);
    }
    private static void rowBudgetAdd() throws java.io.IOException {
        int[] b = sRowBudget.get();
        if (b == null) { b = new int[1]; sRowBudget.set(b); }
        if (++b[0] > 50000) throw new java.io.IOException("carpeta demasiado grande");
    }
    private static final ThreadLocal<int[]> sScanCount = new ThreadLocal<>();
    private static final ThreadLocal<java.util.Set<String>> sVisited =
            ThreadLocal.withInitial(java.util.HashSet::new);
    private static boolean visitDoc(String docId, int depth) throws java.io.IOException {
        java.util.Set<String> v = sVisited.get();
        if (depth == 0) v.clear();
        // R28: duplicate/alias docId = skip + partial, never abort scan.
        if (docId == null) { lastCollectTruncated = true; return false; }
        if (!v.add(docId)) { lastCollectTruncated = true; return false; }
        if (v.size() > 50000) throw new java.io.IOException("carpeta demasiado grande");
        return true;
    }
    static volatile boolean lastCollectTruncated;
    static volatile boolean lastExtractedTruncated; // R38
    private static void collectTreeFiles(ContentResolver cr, Uri tree, String docId,
            int depth, List<String[]> out) throws Exception {
        checkCancelled(); touchOp();
        int[] scanned = sScanCount.get();
        if (depth == 0 || scanned == null) { scanned = new int[1]; sScanCount.set(scanned); }
        if (depth == 0) lastCollectTruncated = false;
        if (depth > 12) { lastCollectTruncated = true; return; }
        if (!visitDoc(docId, depth)) return;
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, docId);
        List<String[]> rows = new ArrayList<>();
        try (Cursor c = cr.query(children, new String[]{
                DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                DocumentsContract.Document.COLUMN_MIME_TYPE}, null, null, null, SetupActivity.opSignal())) {
            if (c == null) throw new java.io.IOException("no se pudo leer la carpeta");
            while (c.moveToNext()) { checkCancelled(); if (++scanned[0] > 50000) throw new java.io.IOException("carpeta demasiado grande"); rows.add(new String[]{c.getString(0), c.getString(1), c.getString(2)}); }
        }
        for (String[] r : rows) {
            checkCancelled();
            if (out.size() > 50000) throw new java.io.IOException("carpeta demasiado grande");
            if (r[0] == null || r[1] == null) { lastCollectTruncated = true; continue; } // R39 SAF null = partial, never silent
            if (DocumentsContract.Document.MIME_TYPE_DIR.equals(r[2])) {
                if (r[1].toLowerCase(Locale.US).endsWith(".data")) continue;
                collectTreeFiles(cr, tree, r[0], depth + 1, out);
            } else {
                out.add(new String[]{r[1], r[0]});
            }
        }
    }

    private void importDlcs(List<String[]> docs, Uri tree, boolean quietUnknown) {
        importDlcs(docs, tree, quietUnknown, -1);
    }
    private void importDlcs(List<String[]> docs, Uri tree, boolean quietUnknown, int preGen) {
        importDlcs(docs, tree, quietUnknown, preGen, null);
    }
    private void importDlcs(List<String[]> docs, Uri tree, boolean quietUnknown, int preGen, String scanNotice) {
        if (preGen < 0 && (busy || gameAlive())) return;
        if (preGen >= 0 && gameAlive()) { releaseOp(preGen);
            noteResult(getString(R.string.picker_discarded), true); setBusy(false); return; }
        int gen = preGen >= 0 ? preGen : acquireOp(OP_DLC);
        if (gen < 0) noteResult(getString(R.string.picker_discarded), true);
        if (gen < 0) return;
        setBusy(true);
        final Context appCtx = getApplicationContext();
        final ContentResolver cr = appCtx.getContentResolver();
        Thread _thr_import_dlc = new Thread(() -> {
            try {
                if (tree != null) extractAuroraArt(appCtx, cr, tree, docs, false);
                List<String> messages = new ArrayList<>();
                if (scanNotice != null) messages.add(scanNotice); // R40 never overwritten
                messages.addAll(installDlcs(appCtx, cr, docs, tree, quietUnknown,
                        s -> { SetupActivity a = sUi == null ? null : sUi.get(); if (a != null) a.post(s); }));
                // R16: Aurora art validated from nxeart confirms even
                // when all DLC were already installed (ISO-first users
                // recover Aurora by picking the folder once).
                checkCancelled(); // R35: cancel in the tail is not success
                if (tree != null) {
                    // R34: art confirms only with a valid copy; a
                    // DLC-only folder must not leave Aurora orphaned.
                    if (GameFiles.hasValidGameRoot(appCtx)) commitPendingAuroraArt(appCtx);
                    else new File(auroraArtFile(appCtx).getParentFile(),
                            "aurora.jpg.pending").delete();
                }
                int n = DlcAssets.presentCount(appCtx);
                int prepared = DlcAssets.preparedCount(appCtx);
                if (prepared > 0) messages.add(appCtx.getString(
                        R.string.dlc_prepared, prepared, DlcAssets.infos().size()));
                if (quietUnknown && messages.isEmpty())
                    messages.add(appCtx.getString(R.string.dlc_none_found));
                StringBuilder sb = new StringBuilder(appCtx.getString(R.string.dlc_summary, n));
                for (int mi = 0; mi < Math.min(messages.size(), 20); mi++)
                    sb.append("\n").append(messages.get(mi));
                if (messages.size() > 20) sb.append("\n… y ").append(messages.size() - 20).append(" más");
                // R41: scanNotice is an error by construction; never
                // classify a partial scan as success by localized text.
                boolean dlcErr = scanNotice != null;
                for (String m : messages) if (m.contains("parcial") || m.contains("falló") || m.contains("primeros 64") || m.contains("No se pudo") || m.contains("no es") || m.contains("MD5") || m.contains("error") || m.contains("no coincide") || m.contains("Algo falló")) dlcErr = true;
                noteResult(sb.toString(), dlcErr);
                final boolean dlcErrFinal = dlcErr; // R42 lambda capture
                releaseOp(gen);
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.ui.post(() -> {
                    if (a.isFinishing() || a.isDestroyed()) return;
                    a.setBusy(false);
                    if (a.status != null) {
                        a.status.setTextColor(dlcErrFinal ? COL_ERROR : COL_TURQUOISE); // R42
                        a.status.setText(sb.toString());
                    }
                    a.buildLauncherScreen();
                    if (a.status != null) {
                        a.status.setTextColor(dlcErrFinal ? COL_ERROR : COL_TURQUOISE);
                        a.status.setText(sb.toString());
                    }
                });
            } catch (ImportCancelled e) {
                int n = sDlcInstalledThisOp;
                noteResult(n > 0 ? appCtx.getString(R.string.import_cancelled_dlc, n)
                        : appCtx.getString(R.string.import_cancelled), false);
                new File(auroraArtFile(appCtx).getParentFile(), "aurora.jpg.pending").delete();
                releaseOp(gen);
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.ui.post(() -> {
                    if (!a.isFinishing() && !a.isDestroyed()) a.buildLauncherScreen();
                });
            } catch (Throwable e) {
                new File(auroraArtFile(appCtx).getParentFile(), "aurora.jpg.pending").delete();
                noteResult(appCtx.getString(R.string.err_generic), true);
                releaseOp(gen);
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.ui.post(() -> {
                    if (!a.isFinishing() && !a.isDestroyed()) a.buildLauncherScreen();
                });
            } finally {
                releaseOp(gen);
            }
        }, "import-dlc"); if (!tryStart(_thr_import_dlc, gen)) { releaseOp(gen); setBusy(false);  noteResult(getString(R.string.err_generic), true); if (status != null) { status.setTextColor(COL_ERROR); status.setText(R.string.err_generic); } }
    }

    // --- delete save / remove game ------------------------------------------
    /** Second destructive confirmation: Cancel is the positive/right
     *  button (same spot as step 1's Continuar, so a double tap lands
     *  on Cancel), destructive is negative/left, disabled 900 ms and
     *  never the initial focus. */
    private void showDestructiveSecond(CharSequence message, int destructiveLabel, Runnable action) {
        AlertDialog dlg = DialogPad.builder(this, R.style.AppDialogTheme)
                .setMessage(message)
                .setPositiveButton(android.R.string.cancel, null)
                .setNegativeButton(destructiveLabel, (d, w) -> {
                    // R15: listener runs before dismiss; clear guard
                    // synchronously or reimport/remove-DLC die silently.
                    if (currentDialog == d) { currentDialog = null; dialogOpen = false; }
                    action.run();
                })
                .setOnDismissListener(d -> { if (currentDialog == d) { currentDialog = null; dialogOpen = false; } })
                .create();
        currentDialog = dlg;
        DialogPad.markSafeButton(dlg, AlertDialog.BUTTON_POSITIVE); // R29 inverted
        dlg.setOnShowListener(d -> {
            Button neg = dlg.getButton(AlertDialog.BUTTON_NEGATIVE);
            neg.setEnabled(false);
            neg.postDelayed(() -> neg.setEnabled(true), 900);
            dlg.getButton(AlertDialog.BUTTON_POSITIVE).requestFocus();
        });
        dlg.show();
    }

    private void confirmDeleteSave() { confirmDeleteTwice(false); }
    private void confirmRemoveGameAndDlc() { confirmDeleteTwice(true); }

    /** Two confirmations, destructive button never the default focus:
     *  Cancel is the negative button and Back cancels at either step. */
    private void confirmDeleteTwice(boolean removeGame) {
        if (!canMutate(true) || dialogOpen) return;
        dialogOpen = true; sDialogOwner = new WeakReference<>(this);
        boolean[] secondShown = {false};
        AlertDialog dlg = DialogPad.builder(this, R.style.AppDialogTheme)
                .setMessage(removeGame ? R.string.remove_game_dlc_confirm
                        : R.string.delete_save_confirm)
                .setPositiveButton(R.string.continue_label, (d, w) -> {
                    secondShown[0] = true;
                    showDestructiveSecond(getString(removeGame ? R.string.remove_game_dlc_confirm2
                                    : R.string.delete_save_confirm2),
                            removeGame ? R.string.remove_yes : R.string.delete_yes,
                            () -> runDelete(removeGame));
                })
                .setNegativeButton(android.R.string.cancel, null)
                .setOnDismissListener(d -> { if (!secondShown[0]) { currentDialog = null; dialogOpen = false; } })
                .create();
        currentDialog = dlg;
        dlg.setOnShowListener(d -> dlg.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus());
        dlg.show();
    }

    /** Deletes run off the UI thread: the game dir is gigabytes. */
    private void runDelete(boolean removeGame) {
        if (busy || gameAlive()) { noteResult(getString(R.string.op_running), true); return; }
        int gen = acquireOp(OP_DELETE);
        if (gen < 0) { noteResult(getString(R.string.op_running), true); return; }
        setBusy(true);
        if (status != null) status.setText(R.string.deleting);
        final Context appCtx = getApplicationContext();
        Thread _thr_delete = new Thread(() -> {
            boolean ok = true;
            try {
            if (removeGame) {
                File marker = new File(GameFiles.gameDir(appCtx).getParentFile(), "game.deleting");
                try (FileOutputStream fos = new FileOutputStream(marker)) {
                    fos.write(1); fos.flush(); fos.getFD().sync();
                } catch (Exception e) {
                    // Without the marker a process death mid-delete could
                    // resurrect the game: abort instead of deleting.
                    throw new java.io.IOException("game.deleting marker", e);
                }
                File cfg = GameFiles.configFile(appCtx);
                if (cfg.exists() && !cfg.delete()) ok = false;
                ok = deleteTreeOk(importStagingDir(GameFiles.gameDir(appCtx))) && ok;
                ok = deleteTreeOk(importBackupDir(GameFiles.gameDir(appCtx))) && ok;
                // R13: tombstones FIRST, synced, before data/ goes:
                // death between steps must not resurrect DLC in FULL.
                for (String id : DlcAssets.knownContentIds())
                    ok = DlcAssets.markRemoved(appCtx, id) && ok;
                ok = deleteTreeOk(GameFiles.dataDir(appCtx)) && ok;
                ok = deleteTreeOk(GameFiles.gameDir(appCtx)) && ok;
                // R15: orphan game.trash-* must not resurrect deleted game.
                File[] trashKids = GameFiles.gameDir(appCtx).getParentFile() == null ? null
                        : GameFiles.gameDir(appCtx).getParentFile().listFiles();
                if (trashKids == null && GameFiles.gameDir(appCtx).getParentFile() != null
                        && GameFiles.gameDir(appCtx).getParentFile().isDirectory()) ok = false; // R32 unknown != success
                if (trashKids != null) for (File k : trashKids)
                    if (k.getName().startsWith("game.trash-") || k.getName().contains(".trash-")
                            || k.getName().startsWith("game.import-parked")
                            || k.getName().startsWith("game.incomplete-"))
                        ok = deleteTreeOk(k) && ok;
                // R40 failed core delete must not destroy Aurora/settings.
                if (ok) {
                    File settings = new File(GameFiles.configFile(appCtx).getParentFile(), "settings.txt");
                    if (settings.exists()) ok = settings.delete() && ok;
                    if (!appCtx.getSharedPreferences("dlc_seal", Context.MODE_PRIVATE).edit().clear().commit()) ok = false;
                    // R32: sweep whole art dir (.bad/.part included).
                    ok = deleteTreeOk(auroraArtFile(appCtx).getParentFile()) && ok;
                }
                if (ok) { for (String id : DlcAssets.knownContentIds()) ok = DlcAssets.clearRemoved(appCtx, id) && ok; ok = (!marker.exists() || marker.delete()) && ok; if (ok) { sDeleteInterrupted = false; sSaveDeleteInterrupted = false; new File(marker.getParentFile(), "save.deleting").delete(); } }
            } else {
                File saveMarker = new File(GameFiles.gameDir(appCtx).getParentFile(), "save.deleting");
                try (FileOutputStream fos = new FileOutputStream(saveMarker)) {
                    fos.write(1); fos.flush(); fos.getFD().sync();
                } catch (Exception e) { throw new java.io.IOException("save.deleting marker", e); }
                File[] kids = GameFiles.dataDir(appCtx).listFiles();
                if (kids == null && GameFiles.dataDir(appCtx).exists()) ok = false;
                if (kids != null) for (File k : kids) {
                    if (k.getName().equals("dlc")) continue;
                    if (k.getName().equals("0000000000000000")) {
                        // R6: profile tree also holds native-installed
                        // DLC + headers; text promises DLC conserved.
                        ok = deleteProfileKeepingDlc(k) && ok;
                        continue;
                    }
                    ok = deleteTreeOk(k) && ok;
                }
                if (ok) ok = !saveMarker.exists() || saveMarker.delete();
                sSaveDeleteInterrupted = !ok;
            }
            } catch (Throwable e) {
                Log.w("SetupActivity", "delete failed", e);
                ok = false;
            }
            if (removeGame && ok) { sCover = null; sCoverTried = false; }
            if (removeGame && !ok) sDeleteInterrupted = true;
            final boolean done = ok;
            noteResult(appCtx.getString(done
                    ? (removeGame ? R.string.remove_game_dlc_done : R.string.delete_save_done)
                    : R.string.err_generic), !done);
            releaseOp(gen); // R36 publish flags/result before release
            SetupActivity a = sUi == null ? null : sUi.get();
            if (a != null) a.ui.post(() -> {
                if (removeGame && done) { sCover = null; sCoverTried = false; }
                if (a.isFinishing() || a.isDestroyed()) return;
                a.setBusy(false);
                a.buildLauncherScreen();
            });
        }, "delete"); if (!tryStart(_thr_delete, gen)) { releaseOp(gen); setBusy(false);  noteResult(getString(R.string.err_generic), true); if (status != null) { status.setTextColor(COL_ERROR); status.setText(R.string.err_generic); } }
    }

    private static boolean deleteProfileKeepingDlc(File prof) {
        try { if (java.nio.file.Files.isSymbolicLink(prof.toPath())) return prof.delete(); } catch (Exception ignored) { }
        boolean ok = true;
        File[] titles = prof.listFiles();
        if (titles == null && prof.exists()) return false;
        if (titles != null) for (File title : titles) {
            if (!title.getName().equalsIgnoreCase(BuildConfig.TITLE_ID)) {
                ok = deleteTreeOk(title) && ok; continue;
            }
            File[] parts = title.listFiles();
            if (parts == null && title.exists()) { ok = false; continue; }
            if (parts != null) for (File part : parts) {
                if (part.getName().equals("00000002")) continue;
                if (part.getName().equalsIgnoreCase("Headers")) {
                    File[] hs = part.listFiles();
                    if (hs == null && part.exists()) ok = false;
                    if (hs != null) for (File h : hs)
                        if (!h.getName().equals("00000002")) ok = deleteTreeOk(h) && ok;
                    continue;
                }
                ok = deleteTreeOk(part) && ok;
            }
        }
        return ok;
    }

    /** R41: cancelled staging leaves the adoptable name before any
     *  byte is deleted; death during cleanup then only leaves trash. */
    private static void discardCancelledStaging(File staging) {
        if (staging == null || !staging.exists()) return;
        // R42: cancel may predate staging ownership, so the confirm
        // handler may never have written the marker. Write+sync it
        // here, before the rename, and use a name adoption sweeps
        // but never restores (game.cancelled-* is not game.trash-*).
        try (java.io.FileOutputStream o = new java.io.FileOutputStream(
                new File(staging, ".import-cancelled"))) {
            o.write(1); o.flush(); o.getFD().sync();
        } catch (Exception ignored) { }
        File parent = staging.getParentFile();
        if (parent != null) {
            File trash = new File(parent, "game.cancelled-" + java.util.UUID.randomUUID());
            if (staging.renameTo(trash)) { enqueueCleanup(trash); return; }
        }
        // Rename failed: kill promotion markers first (deleteTreeOk
        // order), cancelled marker last.
        deleteTreeOk(staging);
    }

    private static boolean deleteTreeOk(File f) {
        touchOp();
        if (f == null) return true;
        if (!f.exists()) {
            // Broken symlink: exists() is false but the path is occupied.
            try {
                if (java.nio.file.Files.isSymbolicLink(f.toPath())) return f.delete();
            } catch (Exception ignored) { }
            return true;
        }
        try {
            if (java.nio.file.Files.isSymbolicLink(f.toPath())) return f.delete();
        } catch (Exception ignored) { }
        boolean ok = true;
        if (f.isDirectory()) {
            // R41: promotion markers die first and the cancelled
            // marker last, so death mid-delete cannot resurrect a
            // cancelled validated staging.
            for (String marker : new String[]{".import-validated", ".import-complete"}) {
                File m = new File(f, marker);
                if (m.exists()) ok = deleteTreeOk(m) && ok;
            }
            File[] kids = f.listFiles();
            if (kids != null) for (File k : kids) {
                String n = k.getName();
                if (n.equals(".import-validated") || n.equals(".import-complete")
                        || n.equals(".import-cancelled")) continue;
                ok = deleteTreeOk(k) && ok;
            }
            File cancelled = new File(f, ".import-cancelled");
            if (cancelled.exists()) ok = deleteTreeOk(cancelled) && ok;
        }
        // R16: async cleanup may delete the same tree concurrently;
        // "already gone" is success, not a fake interrupted delete.
        boolean gone = f.delete() || !f.exists();
        return gone && ok;
    }

    /** ISO or bare default.xex picked with the document picker. */
    private void importFile(Uri uri) {
        if (busy || gameAlive()) return;
        int gen = acquireOp(OP_IMPORT);
        if (gen < 0) return;
        setBusy(true);
        final String[] nameBox = {""};
        post(getString(R.string.status_reading, ""));
        // (Caza ronda 7, A4-R7-04.) The worker thread below used to capture
        // this (the activity) through its lambda -- getContentResolver(),
        // GameFiles.gameDir(this), this::postProgress -- so a destroyed
        // activity (Back mid-import) could not be collected until a ~7 GB
        // import finished. The thread now holds only a WeakReference to
        // the activity plus the application context, which outlives any
        // activity and is all the import needs: ContentResolver, files
        // dir, strings, prefs. Progress posts go through the weak
        // reference and postProgress() itself re-checks liveness on the
        // UI thread before touching a view. The deliberate R9-F1 design
        // is unchanged: Back does NOT cancel the import -- it completes,
        // game_root.txt is written, and only the launch is suppressed
        // (finish() checks the weak reference before launching).
        final WeakReference<SetupActivity> selfRef = new WeakReference<>(this);
        final Context appCtx = getApplicationContext();
        final ContentResolver appResolver = appCtx.getContentResolver();
        Thread _thr_import = new Thread(() -> {
            File dest = GameFiles.gameDir(appCtx);
            File staging = importStagingDir(dest);
            // (Caza ronda 6, A4-R6-08.) Si la promocion falla, staging
            // guarda la unica copia buena del import completo: el finally
            // NO debe borrarlo (ver el catch de promoteStagedImport abajo).
            boolean promotionFailed = false; boolean stagingOwned = false;
            // Progress/status callbacks that never retain the activity:
            // the weak reference is dereferenced per event, and a dead
            // activity simply stops receiving updates (the import
            // continues to completion).
            IsoExtractor.Progress progress = (s, done, total) -> {
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.postProgress(s, done, total);
            };
            Consumer<String> poster = s -> {
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.post(s);
            };
            try {
                checkCancelled();
                nameBox[0] = displayName(appResolver, uri);
                String magic = probeMagic(appResolver, uri);
                if (magic.startsWith("PK")) {
                    throw new Exception(appCtx.getString(R.string.err_zip_unsupported, nameBox[0]));
                }
                // (Hunt v1.4.6 ronda 4, A4-R4-02.) Everything below used to
                // write straight into dest: a failure after default.xex
                // landed left a partial folder that hasValidGameRoot
                // accepted (it only checked existence), and the skip-by-size
                // in the extractors meant a re-import never repaired it.
                // Now the whole import lands in a fresh staging dir next
                // to dest; dest is only replaced, atomically by rename,
                // once the import is complete and the title is verified.
                // A failure leaves dest untouched (previous install, or
                // no install) and staging is deleted in the finally.
                // A fresh staging dir also makes the skip-by-size moot:
                // no output file exists yet, so nothing is ever skipped.
                if (!parkCompleteStaging(staging))
                    throw new java.io.IOException("No se pudo apartar la copia anterior validada; importación detenida sin borrarla.");
                deleteTree(staging);
                if (staging.exists() || !staging.mkdirs())
                    throw new java.io.IOException("No se pudo preparar la carpeta de importación (quedó una carpeta anterior sin poder borrar o falta espacio).");
                stagingOwned = true; sStagingOwned = true;
                checkCancelled();
                IsoExtractor iso = IsoExtractor.open(appResolver, uri);
                File xex;
                if (iso != null) {
                    // (Ronda 7, auditor F — R7-F1.) Sin try/finally, un
                    // extractAll() que tira (ISO truncado, I/O del provider)
                    // dejaba el canal + PFD del ISO abiertos: iso.close()
                    // nunca se alcanzaba. Las ramas SVOD y STFS de
                    // importPackage/importTree SI cierran en finally; esta
                    // era la unica que no.
                    try {
                        // (Caza ronda 6, A4-R6-05.) Pre-cheque de espacio
                        // libre con el total del listado, antes de escribir
                        // nada. list() se recorre dos veces (aqui y en
                        // extractAll): solo son metadatos de directorio.
                        // Dentro del try para que un fallo aqui tambien
                        // cierre el canal (R7-F1).
                        long total = 0;
                        for (IsoExtractor.Entry e : iso.list()) if (e.size > 0) total = satAdd(total, e.size);
                        requireFreeSpace(staging, total);
                        xex = iso.extractAll(staging, progress);
                    } finally {
                        iso.close();
                    }
                    if (xex == null) throw new Exception(appCtx.getString(R.string.err_no_xex_in_iso));
                } else if ((xex = importPackage(appCtx, appResolver, uri, nameBox[0], staging, progress, poster)) != null) {
                    // CON/LIVE/PIRS handled
                } else {
                    // not a disc: accept a raw default.xex
                    try (InputStream probe = SafPollInputStream.open(appResolver, uri)) {
                        // (Ronda 5, auditor F — R5-F2.) openInputStream() puede
                        // devolver null (permiso SAF revocado): xexTitleId(null)
                        // tira NPE, que xexTitleId NO caza (solo IOException).
                        if (probe == null) throw new Exception(appCtx.getString(R.string.err_not_iso, nameBox[0]));
                        if (GameFiles.xexTitleId(probe) == null)
                            throw new Exception(appCtx.getString(R.string.err_not_iso, nameBox[0]));
                    }
                    // A bare default.xex can never be complete (no .ipk
                    // bundles): reject before copying megabytes.
                    throw new Exception(appCtx.getString(R.string.err_incomplete_game));
                }
                // Validate the title BEFORE promoting: finish() would only
                // catch a wrong game after the new files already replaced
                // the old install, while game_root.txt still points at the
                // same path — a wrong-title import would then boot as valid.
                validateComplete(appCtx, xex);
                File promoted = promotedXex(staging, dest, xex);
                enterPromoting();
                // R9: protect staging BEFORE the marker write; an IO
                // failure writing the marker used to delete the whole
                // validated import in the finally.
                promotionFailed = true;
                writeImportCompleteMarker(staging);
                try {
                    promoteStagedImport(staging, dest);
                    promotionFailed = false;
                } catch (java.io.IOException e) {
                    // (Caza ronda 6, A4-R6-08.) La promocion fallo con el
                    // import completo en staging: conservarlo para un
                    // reintento (el proximo import lo borra primero) en
                    // vez de borrarlo en el finally.
                    promotionFailed = true;
                    throw e;
                }
                importMark(appCtx, "importFile OK " + nameBox[0]);
                finish(appCtx, selfRef, promoted, null);
            } catch (ImportCancelled e) {
                promotionFailed = false;
                if (stagingOwned) discardCancelledStaging(staging);
                importMark(appCtx, "importFile CANCELLED " + nameBox[0]);
                noteResult(appCtx.getString(R.string.import_cancelled), false);
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.post(appCtx.getString(R.string.cancelling));
            } catch (Throwable e) {
                if (sCancelRequested.get()) {
                    noteResult(appCtx.getString(R.string.import_cancelled), false);
                    SetupActivity a2 = sUi == null ? null : sUi.get();
                    if (a2 != null) a2.post(appCtx.getString(R.string.cancelling));
                    return;
                }
                String diag = diagMessage(appCtx, appResolver, uri, nameBox[0], e);
                importMark(appCtx, "importFile FAILED " + diag);
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.fail(diag);
                else noteResult(diag, true);
            } finally {
                try { if (stagingOwned && !promotionFailed) deleteTree(staging); }
                catch (Throwable ignored) { }
                releaseOp(gen);
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.ui.post(() -> {
                    if (!a.isFinishing() && !a.isDestroyed()
                            && (a.seenStateVersion != sStateVersion || a.busy != sImportRunning)) a.buildLauncherScreen();
                });
            }
        }, "import"); if (!tryStart(_thr_import, gen)) { releaseOp(gen); setBusy(false);  noteResult(getString(R.string.err_generic), true); if (status != null) { status.setTextColor(COL_ERROR); status.setText(R.string.err_generic); } }
    }

    /**
     * CON / LIVE / PIRS picked as a single file: STFS (XBLA, arcade titles) is
     * unpacked entry by entry; a single-file Games-on-Demand image goes through
     * the GDFX path. A multi-part GoD needs its ".data" folder, so the user is
     * pointed at the folder picker. Returns null when the file is not a package.
     * (Caza ronda 7, A4-R7-04.) Static with explicit context: it runs on the
     * import worker thread, so it takes the application context, its
     * ContentResolver and the progress/status callbacks as parameters
     * instead of capturing the activity (getContentResolver(),
     * this::postProgress, post()).
     */
    private static File importPackage(Context appCtx, ContentResolver cr, Uri uri, String name, File dest,
            IsoExtractor.Progress progress, Consumer<String> poster) throws Exception {
        java.nio.ByteBuffer hdr;
        android.os.ParcelFileDescriptor pfd = cr.openFileDescriptor(uri, "r", SetupActivity.opSignal());
        // (Ronda 6, auditor F — R6-F2.) Un fd que no se puede abrir no es
        // "no es un paquete": devolver null hacia que importFile lo tratase
        // como un .xex suelto y fallase con err_not_iso, el mensaje
        // equivocado para un STFS/GoD ilegible. Tirar con el motivo real.
        if (pfd == null) throw new java.io.IOException("cannot open " + uri);
        java.nio.channels.FileChannel ch = new java.io.FileInputStream(pfd.getFileDescriptor()).getChannel();
        try {
            if (ch.size() == 0) throw new Exception(appCtx.getString(R.string.err_pipe_provider));
            hdr = StfsExtractor.readHeader(ch);
        } catch (Exception e) {
            // (Ronda 6, auditor F — R6-F2.) readHeader() puede tirar (I/O a
            // mitad de cabecera): sin este catch el canal y el pfd quedaban
            // abiertos en cada intento fallido — el finally de abajo solo
            // cubre la extraccion, no la lectura de cabecera.
            try { ch.close(); } catch (Exception ignored) { }
            try { pfd.close(); } catch (Exception ignored) { }
            throw e;
        }
        if (hdr == null) { ch.close(); pfd.close(); return null; }
        // Only the game package itself: DLC and nxeart are valid LIVE
        // packages with the same Title ID but no default.xex, and a
        // package of another title must never be extracted as the game.
        if (!StfsExtractor.titleId(hdr).equalsIgnoreCase(BuildConfig.TITLE_ID)) {
            String other = TitleDb.lookup(appCtx, StfsExtractor.titleId(hdr));
            ch.close(); pfd.close();
            throw new Exception(appCtx.getString(R.string.err_wrong_game,
                    other != null ? other : ("Title ID " + StfsExtractor.titleId(hdr)),
                    BuildConfig.GAME_TITLE, BuildConfig.TITLE_ID));
        }
        int ctype = StfsExtractor.contentType(hdr);
        boolean typeOk = StfsExtractor.volumeType(hdr) == StfsExtractor.VOLUME_SVOD
                ? (ctype == StfsExtractor.CONTENT_GOD || ctype == StfsExtractor.CONTENT_XBLA)
                : ctype == StfsExtractor.CONTENT_XBLA;
        if (!typeOk) {
            ch.close(); pfd.close();
            throw new Exception(appCtx.getString(R.string.err_no_xex_in_stfs, name));
        }
        if (StfsExtractor.volumeType(hdr) == StfsExtractor.VOLUME_STFS
                && !StfsExtractor.hasDefaultXex(ch, hdr)) {
            ch.close(); pfd.close();
            throw new Exception(appCtx.getString(R.string.err_no_xex_in_stfs, name));
        }
        dest.mkdirs();
        if (StfsExtractor.volumeType(hdr) == StfsExtractor.VOLUME_SVOD) {
            ch.close(); pfd.close();
            if (hdr.getInt(0x39D) > 1)
                throw new Exception(appCtx.getString(R.string.err_god_needs_folder, name));
            StfsExtractor.Found f = new StfsExtractor.Found(uri, name, hdr, null);
            poster.accept(appCtx.getString(R.string.status_reading, name + " (Games on Demand)"));
            IsoExtractor god = StfsExtractor.openSvod(cr, f, null);
            try {
                // (Caza ronda 6, A4-R6-05.) Pre-cheque de espacio libre.
                long total = 0;
                for (IsoExtractor.Entry e : god.list()) if (e.size > 0) total = satAdd(total, e.size);
                requireFreeSpace(dest, total);
                File xex = god.extractAll(dest, progress);
                if (xex == null) throw new Exception(appCtx.getString(R.string.err_no_xex_in_iso));
                return xex;
            } finally { god.close(); }
        }
        poster.accept(appCtx.getString(R.string.status_reading, name + " (STFS)"));
        try {
            // (Caza ronda 6, A4-R6-05.) Pre-cheque de espacio libre con el
            // total de la tabla de archivos, antes de escribir nada.
            // Dentro del try para que un fallo aqui tambien cierre el
            // canal y el PFD (misma familia que R6-F2).
            StfsExtractor.Stfs stfs = new StfsExtractor.Stfs(ch, hdr);
            long total = 0;
            for (StfsExtractor.Stfs.Entry e : stfs.fileTable()) if (e.length > 0) total = satAdd(total, e.length);
            requireFreeSpace(dest, total);
            File xex = stfs.extractAll(dest, progress);
            if (xex == null) throw new Exception(appCtx.getString(R.string.err_no_xex_in_stfs, name));
            return xex;
        } finally { ch.close(); pfd.close(); }
    }

    /** Already-extracted folder picked with the tree picker: copy it in. */
    private void importTree(Uri tree) {
        if (busy || gameAlive()) return;
        int gen = acquireOp(OP_IMPORT);
        if (gen < 0) return;
        setBusy(true);
        post(getString(R.string.status_searching));
        // (Caza ronda 7, A4-R7-04.) Same weak-reference + application-
        // context split as importFile() above: the worker thread holds no
        // strong reference to this activity (see there for the R9-F1 note).
        final WeakReference<SetupActivity> selfRef = new WeakReference<>(this);
        final Context appCtx = getApplicationContext();
        final ContentResolver appResolver = appCtx.getContentResolver();
        Thread _thr_import_tree = new Thread(() -> {
            File dest = GameFiles.gameDir(appCtx);
            File staging = importStagingDir(dest);
            // (Caza ronda 6, A4-R6-08.) Igual que en importFile: si la
            // promocion falla, staging guarda la unica copia buena.
            boolean promotionFailed = false; boolean stagingOwned = false;
            IsoExtractor.Progress progress = (s, done, total) -> {
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.postProgress(s, done, total);
            };
            Consumer<String> poster = s -> {
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.post(s);
            };
            try {
                // Collect DLC docs BEFORE copying gigabytes: a scan
                // failure degrades to a message, never kills a valid
                // game import, and cancellation lands early.
                List<String[]> docs = new ArrayList<>();
                String dlcScanError = null;
                try {
                    collectTreeFiles(appResolver, tree,
                            DocumentsContract.getTreeDocumentId(tree), 0, docs);
                } catch (ImportCancelled e) {
                    throw e;
                } catch (Exception e) {
                    dlcScanError = e.getMessage() == null ? e.toString() : e.getMessage();
                    // keep partial docs: DLC found before the failure still counts
                }
                if (lastCollectTruncated && dlcScanError == null)
                    dlcScanError = "carpeta demasiado profunda";
                checkCancelled();
                extractAuroraArt(appCtx, appResolver, tree, docs, false);
                // (Hunt v1.4.6 ronda 4, A4-R4-02.) Staging dir, same as
                // importFile: nothing is written into dest until the
                // import is complete and the title verified.
                // R7 fallback entre candidatos: extracted first, package
                // second (and vice versa); a truncated extracted copy no
                // longer suppresses the good package beside it.
                // R8 candidates: every package + extracted folder,
                // ranked complete > unknown > known-incomplete.
                java.util.List<StfsExtractor.Found> pkgs = StfsExtractor.findAllInTree(
                        appResolver, tree, DocumentsContract.getTreeDocumentId(tree),
                        BuildConfig.TITLE_ID);
                java.util.List<String[]> extractedCands = findExtractedCandidates(
                        appResolver, tree, DocumentsContract.getTreeDocumentId(tree));
                // Both scans swallow a cancelled query as "truncated": without
                // this check, cancelling on the last folder reported
                // err_scan_partial instead of the cancellation.
                checkCancelled();
                // unified attempt list: {rank, depth, path, kind, index}
                java.util.List<Object[]> attempts = new ArrayList<>();
                for (int i = 0; i < pkgs.size(); i++) {
                    StfsExtractor.Found f = pkgs.get(i);
                    attempts.add(new Object[]{f.rank, f.depth, f.path, 1, i});
                }
                for (int i = 0; i < extractedCands.size(); i++) {
                    String[] c = extractedCands.get(i);
                    attempts.add(new Object[]{Integer.parseInt(c[2]),
                            Integer.parseInt(c[3]), c[1], 0, i});
                }
                attempts.sort((a, b) -> {
                    int d = Integer.compare((Integer) b[0], (Integer) a[0]);
                    if (d != 0) return d;
                    d = Integer.compare((Integer) a[1], (Integer) b[1]);
                    return d != 0 ? d : ((String) a[2]).compareTo((String) b[2]);
                });
                boolean attemptsTruncated = attempts.size() > 8; // R42 honest partial
                if (attemptsTruncated) attempts = attempts.subList(0, 8);
                if (attempts.isEmpty())
                    throw new Exception(appCtx.getString(StfsExtractor.lastScanTruncated || lastExtractedTruncated
                            ? R.string.err_scan_partial : R.string.err_no_xex_in_folder));
                File xex = null;
                Exception bestErr = null;
                if (!parkCompleteStaging(staging))
                    throw new Exception("No se pudo apartar la copia anterior validada; importación detenida sin borrarla.");
                for (Object[] att : attempts) {
                boolean usePkg = (Integer) att[3] == 1;
                StfsExtractor.Found pkg = usePkg ? pkgs.get((Integer) att[4]) : null;
                String[] extCand = usePkg ? null : extractedCands.get((Integer) att[4]);
                if (pkg != null && pkg.svodNoData) {
                    if (bestErr == null) bestErr = new Exception(
                            appCtx.getString(R.string.err_god_needs_folder, pkg.name));
                    continue;
                }
                try {
                deleteTree(staging);
                if (staging.exists() || !staging.mkdirs())
                    throw new java.io.IOException("No se pudo preparar la carpeta de importación (quedó una carpeta anterior sin poder borrar o falta espacio).");
                stagingOwned = true; sStagingOwned = true;
                if (usePkg && pkg.volumeType() == StfsExtractor.VOLUME_SVOD) {
                    poster.accept(appCtx.getString(R.string.status_reading, pkg.name + " (Games on Demand)"));
                    IsoExtractor god = StfsExtractor.openSvod(appResolver, pkg, tree);
                    try {
                        long total = 0;
                        for (IsoExtractor.Entry e : god.list()) if (e.size > 0) total = satAdd(total, e.size);
                        requireFreeSpace(staging, total);
                        xex = god.extractAll(staging, progress);
                    } finally { god.close(); }
                    if (xex == null) throw new Exception(appCtx.getString(R.string.err_no_xex_in_iso));
                } else if (usePkg) {
                    poster.accept(appCtx.getString(R.string.status_reading, pkg.name + " (STFS)"));
                    android.os.ParcelFileDescriptor pfd = appResolver.openFileDescriptor(pkg.headerDoc, "r", SetupActivity.opSignal());
                    if (pfd == null) throw new java.io.IOException("cannot open " + pkg.headerDoc);
                    java.nio.channels.FileChannel ch = new java.io.FileInputStream(pfd.getFileDescriptor()).getChannel();
                    try {
                        StfsExtractor.Stfs stfs = new StfsExtractor.Stfs(ch, pkg.hdr);
                        long total = 0;
                        for (StfsExtractor.Stfs.Entry e : stfs.fileTable()) if (e.length > 0) total = satAdd(total, e.length);
                        requireFreeSpace(staging, total);
                        xex = stfs.extractAll(staging, progress);
                    }
                    finally { ch.close(); pfd.close(); }
                    if (xex == null) throw new Exception(appCtx.getString(R.string.err_no_xex_in_stfs, pkg.name));
                } else {
                    // Copy ONLY the candidate subtree, not the whole pick.
                    long[] counter = {0};
                    long treeTotal = treeSize(appResolver, tree, extCand[0], 0);
                    requireFreeSpace(staging, treeTotal);
                    long[] copiedBytes = {0};
                    copyTree(appCtx, appResolver, poster, progress, treeTotal, copiedBytes,
                            tree, extCand[0], staging, counter, 0);
                    xex = findXex(staging, 0);
                }
                if (xex == null) throw new Exception(appCtx.getString(R.string.err_no_xex_in_folder));
                File valid = findValidXex(staging, 0);
                if (valid != null) xex = valid;
                validateComplete(appCtx, xex);
                bestErr = null; break;
                } catch (ImportCancelled e) { throw e; }
                  catch (Exception e) { if (sCancelRequested.get()) throw new ImportCancelled(); if (bestErr == null) bestErr = e; xex = null; }
                }
                if (xex == null) throw attemptsTruncated
                        ? new Exception(appCtx.getString(R.string.err_scan_partial)
                                + (bestErr != null ? " " + bestErr.getMessage() : ""))
                        : bestErr != null ? bestErr
                        : new Exception(appCtx.getString(R.string.err_no_xex_in_folder));
                // Same folder, same scan: import every verified DLC
                // found anywhere inside it, so game + 7 DLC in one
                // folder need a single pick. DLC first, promote last:
                // a DLC-scan failure must not leave a promoted game
                // with no game_root.txt behind.
                // R16: validated game is conserved BEFORE DLC phase;
                // cancelling during DLC used to delete it in finally.
                promotionFailed = true;
                try { writeImportValidatedMarker(staging); } catch (Exception ignored) { }
                List<String> dlcMessages = docs.isEmpty()
                        ? new ArrayList<>()
                        : installDlcs(appCtx, appResolver, docs, tree, true, poster);
                if (dlcScanError != null)
                    dlcMessages.add(appCtx.getString(R.string.dlc_scan_partial, dlcScanError));
                File promoted = promotedXex(staging, dest, xex);
                enterPromoting();
                promotionFailed = true;
                writeImportCompleteMarker(staging);
                promoteStagedImport(staging, dest);
                promotionFailed = false;
                importMark(appCtx, "importTree OK dlc=" + dlcMessages);
                commitPendingAuroraArt(appCtx);
                finish(appCtx, selfRef, promoted, dlcMessages);
            } catch (ImportCancelled e) {
                // R18: cancel means discard, as the confirm text
                // promises. Validated staging must not install on
                // next launch; process death without cancel still
                // recovers via the validated marker.
                promotionFailed = false;
                try { if (stagingOwned) discardCancelledStaging(staging); } catch (Throwable ignored) { }
                new File(auroraArtFile(appCtx).getParentFile(), "aurora.jpg.pending").delete();
                importMark(appCtx, "importTree CANCELLED");
                int n = sDlcInstalledThisOp;
                noteResult(n > 0 ? appCtx.getString(R.string.import_cancelled_dlc, n)
                        : appCtx.getString(R.string.import_cancelled), false);
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.post(appCtx.getString(R.string.cancelling));
            } catch (Throwable e) {
                new File(auroraArtFile(appCtx).getParentFile(), "aurora.jpg.pending").delete();
                importMark(appCtx, "importTree FAILED " + e.getMessage());
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.fail(e.getMessage());
                else noteResult(e.getMessage(), true);
            } finally {
                try { if (stagingOwned && !promotionFailed) deleteTree(staging); }
                catch (Throwable ignored) { }
                releaseOp(gen);
                SetupActivity a = sUi == null ? null : sUi.get();
                if (a != null) a.ui.post(() -> {
                    if (!a.isFinishing() && !a.isDestroyed()
                            && (a.seenStateVersion != sStateVersion || a.busy != sImportRunning)) a.buildLauncherScreen();
                });
            }
        }, "import-tree"); if (!tryStart(_thr_import_tree, gen)) { releaseOp(gen); setBusy(false);  noteResult(getString(R.string.err_generic), true); if (status != null) { status.setTextColor(COL_ERROR); status.setText(R.string.err_generic); } }
    }

    // (Caza ronda 7, A4-R7-04.) Static with explicit context: runs on the
    // import worker thread, so the resolver and the status callback come
    // in as parameters instead of capturing the activity.
    private static void copyTree(Context appCtx, ContentResolver cr, Consumer<String> poster,
            IsoExtractor.Progress progress, long totalBytes, long[] copiedBytes,
            Uri tree, String docId, File dest, long[] counter, int depth) throws Exception {
        checkCancelled();
        if (depth > 12) throw new java.io.IOException("carpeta demasiado grande o profunda");
        if (!visitDoc(docId, depth)) throw new java.io.IOException("carpeta con alias duplicado; copia parcial rechazada"); // R30
        if (++counter[0] > 50000) throw new java.io.IOException("carpeta demasiado grande");
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, docId);
        List<String[]> rows = new ArrayList<>();
        try (Cursor c = cr.query(children, new String[]{
                DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                DocumentsContract.Document.COLUMN_MIME_TYPE,
                DocumentsContract.Document.COLUMN_SIZE}, null, null, null, SetupActivity.opSignal())) {
            if (c == null) throw new java.io.IOException("no se pudo leer la carpeta");
            rowBudgetBegin(depth);
            while (c.moveToNext()) { checkCancelled(); touchOp(); rowBudgetAdd(); if (counter[0] + rows.size() > 50000) throw new java.io.IOException("carpeta demasiado grande"); rows.add(new String[]{c.getString(0), c.getString(1), c.getString(2), c.getString(3)}); }
        }
        java.util.Set<String> seenNames = new java.util.HashSet<>();
        for (String[] r : rows) {
            checkCancelled();
            String name = r[1] == null ? "file" : r[1].replace("/", "_").replace("\\", "_");
            if (name.equals(".") || name.equals("..") || name.isEmpty()) continue;
            if (name.equalsIgnoreCase("nxeart") || name.startsWith(".import-")) continue;
            if (!seenNames.add(name.toLowerCase(Locale.US))) {
                throw new java.io.IOException("nombres duplicados en la carpeta: " + name);
            }
            File out = new File(dest, name);
            if (!out.getCanonicalPath().startsWith(dest.getCanonicalPath() + File.separator)) throw new java.io.IOException("ruta fuera de destino: " + out.getName());
            if (DocumentsContract.Document.MIME_TYPE_DIR.equals(r[2])) {
                if (name.toLowerCase(Locale.US).endsWith(".data")) continue;
                out.mkdirs();
                copyTree(appCtx, cr, poster, progress, totalBytes, copiedBytes, tree, r[0], out, counter, depth + 1);
            } else {
                requireFreeSpace(dest, 0, FREE_SPACE_MARGIN_BYTES);
                Uri doc = DocumentsContract.buildDocumentUriUsingTree(tree, r[0]);
                final long baseCopied = copiedBytes[0];
                long declaredFromSameOpen = -1;
                try (InputStream in = SafPollInputStream.open(cr, doc)) {
                    if (in instanceof SafPollInputStream)
                        declaredFromSameOpen = ((SafPollInputStream) in).declaredLength();
                    IsoExtractor.copyStream(in, out, (st, done, tot) -> {
                        touchOp();
                        if (progress != null) progress.onProgress(name, baseCopied + done, totalBytes);
                    });
                }
                // A short SAF copy must fail loudly with numbers, not
                // surface later as an unreadable default.xex header.
                long expected = -1;
                try { expected = r[3] == null ? -1 : Long.parseLong(r[3]); }
                catch (NumberFormatException ignored) { }
                if (expected < 0) expected = declaredFromSameOpen; // R15: no second Binder open
                if (expected >= 0 && out.length() != expected) {
                    throw new java.io.IOException(appCtx.getString(
                            R.string.err_copy_short, name, expected, out.length()));
                }
                // A 0-byte default.xex/.ipk stub (leftover of a failed
                // import in the source folder) must never pass as the
                // game, even when the provider reports no size.
                String lower = name.toLowerCase(Locale.US);
                if ((lower.equals("default.xex") || lower.endsWith(".ipk"))
                        && out.length() <= 0) {
                    throw new java.io.IOException(appCtx.getString(
                            R.string.err_copy_short, name,
                            Math.max(expected, 1), out.length()));
                }
                counter[0]++;
                copiedBytes[0] += out.length();
                if (progress != null) progress.onProgress(name, copiedBytes[0], totalBytes);
                else poster.accept(appCtx.getString(R.string.status_copied, counter[0], name));
            }
        }
    }

    private static File findXex(File dir, int depth) {
        List<File> candidates = new ArrayList<>();
        collectXex(dir, depth, candidates);
        File first = null;
        for (File f : candidates) {
            if (first == null) first = f;
            String tid = GameFiles.xexTitleId(f);
            if (tid != null && tid.equalsIgnoreCase(BuildConfig.TITLE_ID)) return f;
        }
        return first;
    }

    private static void collectXex(File dir, int depth, List<File> out) {
        if (depth > 12 || out.size() > 64) return;
        File[] kids = dir.listFiles();
        if (kids == null) return;
        for (File f : kids) if (f.isFile() && f.getName().equalsIgnoreCase("default.xex")) out.add(f);
        for (File f : kids) if (f.isDirectory()) collectXex(f, depth + 1, out);
    }

    /** Extracted candidates {docId,path,rank,depth}: BFS, sorted rows. */
    private static java.util.List<String[]> findExtractedCandidates(
            ContentResolver cr, Uri tree, String rootDocId) {
        java.util.List<String[]> out = new ArrayList<>();
        lastExtractedTruncated = false; // R38
        java.util.Set<String> seenDirs = new java.util.HashSet<>();
        java.util.ArrayDeque<String[]> q = new java.util.ArrayDeque<>();
        q.add(new String[]{rootDocId, "0", ""});
        int scanned = 0;
        while (!q.isEmpty()) {
            checkCancelled();
            String[] cur = q.poll();
            int depth = Integer.parseInt(cur[1]);
            if (depth > 12) { lastExtractedTruncated = true; continue; }
            Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, cur[0]);
            List<String[]> rows = new ArrayList<>();
            try (Cursor c = cr.query(children, new String[]{
                    DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                    DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                    DocumentsContract.Document.COLUMN_MIME_TYPE,
                    DocumentsContract.Document.COLUMN_SIZE}, null, null, null, SetupActivity.opSignal())) {
                if (c == null) lastExtractedTruncated = true; // R39 null cursor = partial
                while (c != null && c.moveToNext()) {
                    checkCancelled(); touchOp();
                    if (rows.size() > 50000) { lastExtractedTruncated = true; break; }
                    rows.add(new String[]{c.getString(0), c.getString(1), c.getString(2), c.getString(3)});
                }
            } catch (ImportCancelled e) { throw e; } catch (Exception e) { lastExtractedTruncated = true; continue; } // R38
            rows.sort((a, b) -> String.valueOf(a[1]).compareToIgnoreCase(String.valueOf(b[1])));
            java.util.Map<String, Long> sizes = new java.util.HashMap<>();
            boolean hasXex = false, hasIpk = false;
            for (String[] r : rows) {
                if (++scanned > 50000) { lastExtractedTruncated = true; q.clear(); break; }
                String path = cur[2].isEmpty() ? String.valueOf(r[1]) : cur[2] + "/" + r[1];
                if (DocumentsContract.Document.MIME_TYPE_DIR.equals(r[2])) {
                    if (r[1] == null) lastExtractedTruncated = true; // R38 SAF null name
                    if (r[0] == null) lastExtractedTruncated = true; // R39
                    else if (r[1] == null || !r[1].toLowerCase(Locale.US).endsWith(".data")) {
                        if (seenDirs.add(r[0]))
                            q.add(new String[]{r[0], String.valueOf(depth + 1), path});
                        else lastExtractedTruncated = true; // R39 alias folder = partial
                    }
                } else if (r[1] == null) { lastExtractedTruncated = true; // R38
                } else {
                    long size = -1;
                    try { size = r[3] == null ? -1 : Long.parseLong(r[3]); }
                    catch (NumberFormatException ignored) { }
                    if (size > 0) sizes.put(r[1], size);
                    // R18: unknown size (null/0 from provider) is
                    // present-unknown, not absent; rank 1 below.
                    if (r[1].equalsIgnoreCase("default.xex")) hasXex = true;
                    if (r[1].toLowerCase(Locale.US).endsWith(".ipk")) hasIpk = true;
                }
            }
            if (hasXex && hasIpk)
                out.add(new String[]{cur[0], cur[2],
                        String.valueOf(GameFiles.manifestOk(sizes) ? 2
                                : (sizes.size() < 5 ? 1 : 0)),
                        String.valueOf(depth)});
        }
        return out;
    }

    /** True when the tree holds an extracted game: default.xex + an .ipk. */
    private static boolean treeHasExtractedGame(ContentResolver cr, Uri tree, String docId, int depth) {
        checkCancelled();
        if (depth > 12) return false;
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, docId);
        boolean hasXex = false, hasIpk = false;
        List<String> subDirs = new ArrayList<>();
        try (Cursor c = cr.query(children, new String[]{
                DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                DocumentsContract.Document.COLUMN_MIME_TYPE,
                DocumentsContract.Document.COLUMN_SIZE}, null, null, null, SetupActivity.opSignal())) {
            int rowCount = 0;
            while (c != null && c.moveToNext()) {
                checkCancelled(); touchOp();
                if (++rowCount > 50000) break;
                String name = c.getString(1);
                if (DocumentsContract.Document.MIME_TYPE_DIR.equals(c.getString(2))) {
                    if (name == null || !name.endsWith(".data")) subDirs.add(c.getString(0));
                } else if (name != null) {
                    long size = -1;
                    try { size = c.getString(3) == null ? -1 : Long.parseLong(c.getString(3)); }
                    catch (NumberFormatException ignored) { }
                    // Only a non-empty xex + ipk count as an extracted
                    // game: a 0-byte stub must not hijack the folder
                    // away from the real STFS package beside it.
                    if (name.equalsIgnoreCase("default.xex") && size > 0) hasXex = true;
                    if (name.toLowerCase(Locale.US).endsWith(".ipk") && size > 0) hasIpk = true;
                }
            }
        } catch (ImportCancelled e) {
            throw e;
        } catch (Exception e) {
            return false;
        }
        if (hasXex && hasIpk) return true;
        for (String sub : subDirs) if (treeHasExtractedGame(cr, tree, sub, depth + 1)) return true;
        return false;
    }

    /** First 4 bytes of a picked document as printable magic, for errors. */
    private static String probeMagic(ContentResolver cr, Uri uri) {
        try (InputStream in = SafPollInputStream.open(cr, uri)) {
            byte[] b = new byte[4];
            int got = 0, n;
            while (got < 4 && (n = in.read(b, got, 4 - got)) > 0) got += n;
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < got; i++) {
                int c = b[i] & 0xFF;
                sb.append(c >= 0x20 && c < 0x7F ? (char) c : '.');
            }
            return sb.length() == 0 ? "?" : sb.toString().trim();
        } catch (ImportCancelled e) {
            throw e;
        } catch (Exception e) {
            return "?";
        }
    }

    /** Error with what was actually picked: name, size and magic. */
    private static String diagMessage(Context appCtx, ContentResolver cr, Uri uri,
            String name, Throwable e) {
        String detail = e.getMessage() == null ? appCtx.getString(R.string.err_generic) : e.getMessage();
        // R11: never re-hit a possibly hung provider for diagnostics,
        // and probe once, not twice.
        if (sCancelRequested.get() || detail.equals(appCtx.getString(R.string.err_pipe_provider)))
            return appCtx.getString(R.string.err_diag, name, "? bytes", "?", detail);
        long size = pickedFileSize(cr, uri);
        String sizeText = size > 0 ? (size + " bytes") : "? bytes";
        String magic = probeMagic(cr, uri);
        Log.w("SetupActivity", "import failed: " + name + " " + sizeText
                + " magic=" + magic + " : " + detail);
        return appCtx.getString(R.string.err_diag, name, sizeText, magic, detail);
    }

    // --- free-space pre-check (Caza ronda 6, A4-R6-05) --------------------
    // Un ISO 360 ronda 7 GB y el import moria a mitad de copia con una
    // IOException generica tras minutos de trabajo. El chequeo corre ANTES
    // de escribir nada, con el tamano total que list()/fileTable()/el
    // arbol SAF ya conocen, y el error dice "falta espacio" con cifras.
    // UMBRAL: espacio libre >= tamano total + 256 MiB fijos. Fijos, no un
    // %: un 10% de 7 GB (700 MB) castigaria al juego grande sin motivo, y
    // 256 MiB cubren de sobra el resto de escrituras del import
    // (game_root.txt, settings.txt) mas el primer arranque (shader cache).
    // El staging es hermano del destino en el mismo almacenamiento, asi
    // que el total extraido ES lo que tiene que caber; no hay copia
    // temporal aparte. Si el tamano no se puede medir (0) el chequeo solo
    // exige el margen. Si StatFs falla, no se bloquea el import: se sigue
    // como antes (el fallo a mitad de copia sigue siendo posible, pero ya
    // no es el camino normal).
    private static final long FREE_SPACE_MARGIN_BYTES = 256L << 20;

    private static long satAdd(long a, long b) { long r = a + b; return r < 0 ? Long.MAX_VALUE / 2 : r; }

    private static void requireFreeSpace(File dir, long neededBytes) throws java.io.IOException {
        requireFreeSpace(dir, neededBytes, FREE_SPACE_MARGIN_BYTES);
    }

    private static void requireFreeSpace(File dir, long neededBytes, long margin)
            throws java.io.IOException {
        long free;
        try {
            free = new StatFs(dir.getAbsolutePath()).getAvailableBytes();
        } catch (Exception e) {
            return;
        }
        long want = neededBytes < 0 || neededBytes > (1L << 42) ? Long.MAX_VALUE / 2
                : neededBytes + margin;
        // R42: if tracked trash cleanup is freeing the space this
        // import needs, wait for it (cancelable, heartbeat alive)
        // instead of failing on space that is already being freed.
        while (free < want && sCleanupPending.get() > 0
                && Thread.currentThread() == sOpWorker) {
            checkCancelled(); touchOp();
            try { Thread.sleep(100); } catch (InterruptedException e) {
                Thread.currentThread().interrupt(); checkCancelled();
                throw new java.io.IOException("interrumpido liberando espacio");
            }
            try { free = new StatFs(dir.getAbsolutePath()).getAvailableBytes(); }
            catch (Exception e) { return; }
        }
        if (free < want) throw new java.io.IOException("Falta espacio libre: hacen falta "
                + (want >> 20) + " MB y quedan " + (free >> 20)
                + " MB. Libera espacio e inténtalo de nuevo.");
    }

    /** Size of a picked document via OpenableColumns.SIZE; 0 when unknown. */
    private static long pickedFileSize(ContentResolver cr, Uri uri) {
        try (Cursor c = cr.query(uri, new String[]{OpenableColumns.SIZE}, null, null, null, SetupActivity.opSignal())) {
            if (c != null && c.moveToFirst()) return c.getLong(0);
        } catch (Exception ignored) { }
        return 0;
    }

    /** Total bytes of a picked folder tree (metadata only, nothing is read). */
    private static long treeSize(ContentResolver cr, Uri tree, String docId, int depth)
            throws Exception {
        checkCancelled();
        if (depth > 12) throw new java.io.IOException("carpeta demasiado grande o profunda");
        if (!visitDoc(docId, depth)) throw new java.io.IOException("carpeta con alias duplicado"); // R30
        long total = 0;
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, docId);
        try (Cursor c = cr.query(children, new String[]{
                DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                DocumentsContract.Document.COLUMN_MIME_TYPE,
                DocumentsContract.Document.COLUMN_SIZE,
                DocumentsContract.Document.COLUMN_DISPLAY_NAME}, null, null, null, SetupActivity.opSignal())) {
            List<String[]> rows = new ArrayList<>();
            if (c == null) throw new java.io.IOException("no se pudo leer la carpeta");
            rowBudgetBegin(depth);
            while (c.moveToNext()) { checkCancelled(); touchOp(); rowBudgetAdd(); rows.add(new String[]{c.getString(0), c.getString(1), c.getString(2), c.getString(3)}); }
            for (String[] r : rows) {
                if (r[3] != null && (r[3].equalsIgnoreCase("nxeart") || r[3].startsWith(".import-")
                        || (DocumentsContract.Document.MIME_TYPE_DIR.equals(r[1])
                            && r[3].toLowerCase(Locale.US).endsWith(".data")))) continue;
                if (DocumentsContract.Document.MIME_TYPE_DIR.equals(r[1])) {
                    total = satAdd(total, treeSize(cr, tree, r[0], depth + 1));
                } else {
                    try { long v = r[2] == null ? 0 : Long.parseLong(r[2]); if (v > 0) total = satAdd(total, v); } catch (NumberFormatException ignored) { }
                }
            }
        }
        return total;
    }

    // --- staged import (Hunt v1.4.6 ronda 4, A4-R4-02) ----------------------

    /** Sibling of the game dir that holds an import in progress. */
    private static File importStagingDir(File dest) {
        return new File(dest.getParentFile(), dest.getName() + ".import-tmp");
    }

    /** Sibling holding the previous install while a promotion runs. */
    private static File importBackupDir(File dest) {
        return new File(dest.getParentFile(), dest.getName() + ".old");
    }

    private static void deleteTree(File f) { deleteTreeOk(f); }

    /** R16: a complete, marker-validated staging is the only
     *  recoverable copy when promotion died. A new import must park
     *  it aside, never delete it before the new copy validates.
     *  Adoption promotes parked copies when no valid dest exists;
     *  runDelete removes them with the game. */
    private static boolean parkCompleteStaging(File staging) {
        try {
            if (!staging.exists()) return true;
            if (new File(staging, ".import-cancelled").exists()) return true;
            if (!hasImportCompleteMarker(staging) && !hasImportValidatedMarker(staging))
                return true; // unvalidated: never park/restore
            File x = findValidXex(staging, 0);
            if (x == null || !GameFiles.isCompleteGameDir(x.getParentFile()))
                return true;
            File parked = new File(staging.getParentFile(),
                    "game.import-parked-" + java.util.UUID.randomUUID());
            if (!staging.renameTo(parked)) return false;
            File[] sib = parked.getParentFile().listFiles();
            if (sib != null) for (File k : sib)
                if (k.getName().startsWith("game.import-parked") && !k.equals(parked))
                    deleteTreeAsync(k);
            return true;
        } catch (Throwable ignored) { return false; }
    }

    /**
     * Promote a complete staged import to the game dir. The old install
     * (if any) is first renamed aside, then staging takes its place by
     * rename — both renames are within the same parent, so the swap never
     * leaves a half-written game dir behind. On failure the old install
     * is restored when possible. A stale backup from a killed import is
     * dropped: the new import replaces it anyway.
     *
     * (Caza ronda 6, A4-R6-08.) El fallback viejo borraba el arbol viejo
     * cuando el rename fallaba, y si ese borrado fallaba a medias la
     * excepcion hacia que el finally del import borrase staging — la
     * unica copia buena — y quedaba un gameDir parcial. Ahora NO hay
     * fallback destructivo: si el rename a backup falla, se tira SIN
     * tocar el destino (la instalacion anterior queda intacta) y el
     * llamador conserva staging para un reintento (el proximo import lo
     * borra primero). Si falla el rename de staging, el backup se
     * restaura como antes y staging tambien se conserva.
     */
    private static void promoteStagedImport(File staging, File dest) throws java.io.IOException {
        File backup = importBackupDir(dest);
        if (backup.exists()) {
            File trash = new File(backup.getParentFile(),
                    backup.getName() + ".trash-" + java.util.UUID.randomUUID());
            if (!backup.renameTo(trash))
                throw new java.io.IOException("No se pudo apartar la copia anterior; quedó intacta. Vuelve a importar tu copia.");
            enqueueCleanup(trash);
        }
        boolean hadDest = dest.exists();
        if (hadDest && !dest.renameTo(backup)) {
            throw new java.io.IOException("No se pudo reemplazar el juego anterior; quedó intacto. Vuelve a importar tu copia.");
        }
        if (!staging.renameTo(dest)) {
            boolean restored = !hadDest || (backup.exists() && backup.renameTo(dest));
            throw new java.io.IOException(restored
                    ? "No se pudo instalar el juego importado; se restauró el anterior. Vuelve a importar tu copia."
                    : "No se pudo instalar el juego importado ni restaurar el anterior; cierra y vuelve a abrir la app para recuperarlo.");
        }
        deleteTree(backup);
    }

    /**
     * Same file as xex, but under dest after promotion (xex lived in staging).
     *
     * ROOT CAUSE of the 1.69 "default.xex: 0 bytes" import failure:
     * Android's java.net.URI.relativize() deliberately differs from
     * OpenJDK (libcore "Android-changed: App Compat. Interpret ambiguous
     * base path as a file, not a directory"): relativizing
     * /files/game.import-tmp/default.xex against /files/game.import-tmp
     * (no trailing slash, because File.toURI() only adds one for an
     * existing directory and staging was already renamed away) yields
     * "game.import-tmp/default.xex" on Android but "default.xex" on a
     * desktop JVM. The promoted path therefore pointed at
     * game/game.import-tmp/default.xex, which does not exist, and
     * File.length() of a missing file is 0 -- extraction and promotion
     * had actually succeeded. Never use URI.relativize for file paths
     * here: strip the staging prefix as a plain string, with the
     * separator, and fail loudly if xex is not under staging.
     */
    private static File promotedXex(File staging, File dest, File xex) throws java.io.IOException {
        String base = staging.getCanonicalPath();
        String path = xex.getCanonicalPath();
        if (!path.startsWith(base + File.separator))
            throw new java.io.IOException("default.xex fuera de la carpeta de importación: " + path);
        return new File(dest, path.substring(base.length() + 1));
    }

    /**
     * Title-ID gate, factored out of finish() so the imports can run it on
     * the staged xex BEFORE promoting: a wrong game must never replace a
     * good install. finish() runs it again on the promoted xex before
     * writing game_root.txt.
     * (Caza ronda 7, A4-R7-04.) Static with explicit context: called from
     * the import worker threads, so it takes the application context
     * instead of capturing the activity.
     */
    private static void checkXexTitle(Context ctx, File xex) throws Exception {
        String got = GameFiles.xexTitleId(xex);
        String want = BuildConfig.TITLE_ID;
        if (want != null && !want.isEmpty() && !want.equals("00000000")) {
            if (got == null) {
                // Distinguish missing / empty / truncated: length() is 0
                // both for an empty file and for a path that does not
                // exist, and confusing the two cost a full diagnosis
                // round on 1.69 (the file was fine, the path was wrong).
                throw new Exception(ctx.getString(R.string.err_xex_unreadable)
                        + " (default.xex: " + (xex.isFile()
                                ? xex.length() + " bytes"
                                : "no existe en " + xex.getAbsolutePath()) + ")");
            }
            if (!got.equalsIgnoreCase(want)) {
                String other = TitleDb.lookup(ctx, got);
                throw new Exception(ctx.getString(R.string.err_wrong_game,
                        other != null ? other : ("Title ID " + got), BuildConfig.GAME_TITLE, want));
            }
        }
    }

    /**
     * Title-ID gate + write game_root.txt, then straight into the game.
     * Official-port UX: no "installed" screen, no JUGAR button — the game
     * starts right away. Called from import threads, so the launch runs on
     * the UI thread.
     * (Caza ronda 7, A4-R7-04.) Static with explicit context: the import
     * worker threads hold no reference to the activity, so the file work
     * uses the application context and the launch goes through a static
     * main-looper Handler that dereferences the weak reference (see the
     * R9-F1 note in the runnable below).
     */
    private static void finish(Context appCtx, WeakReference<SetupActivity> selfRef, File xex,
            List<String> dlcMessages) throws Exception {
        // Title gate runs here too (finish is also the last check before
        // game_root.txt is written); the imports already ran it on the
        // staged xex before promoting (A4-R4-02).
        checkXexTitle(appCtx, xex);
        File root = xex.getParentFile();
        // (Hunt v1.4.6 ronda 2, A4-R2-02.) Tmp + rename, as GpuDriver.select()
        // does for driver.txt (same reason as launchBundledAsset above: a
        // torn game_root.txt makes the next launch show the reinstall
        // error). The rename runs after the writer closes.
        writeGameRoot(appCtx, root);
        File deletingMarker = new File(GameFiles.gameDir(appCtx).getParentFile(), "game.deleting");
        if (!deletingMarker.exists() || deletingMarker.delete()) sDeleteInterrupted = false;
        else Log.w("SetupActivity", "finish: game.deleting marker remains");
        File saveMarker = new File(GameFiles.gameDir(appCtx).getParentFile(), "save.deleting");
        if (!hasSaveData(appCtx) && (!saveMarker.exists() || saveMarker.delete()))
            sSaveDeleteInterrupted = false;
        try {
            new GraphicsSettings(appCtx).write(appCtx);
        } catch (Exception e) {
            // game_root.txt is already written: a settings failure must
            // not report the whole import as failed or leave the
            // launcher without JUGAR until relaunch.
            Log.w("SetupActivity", "finish: settings write failed", e);
        }
        int dlcCountTmp = 0;
        try { dlcCountTmp = DlcAssets.presentCount(appCtx); }
        catch (Exception e) { Log.w("SetupActivity", "finish: dlc count failed", e); }
        final int dlcCount = dlcCountTmp;
        StringBuilder noted = new StringBuilder(appCtx.getString(R.string.game_ready));
        noted.append("\n").append(appCtx.getString(R.string.dlc_summary, dlcCount));
        boolean notedErr = false;
        if (dlcMessages != null) for (int mi = 0; mi < Math.min(dlcMessages.size(), 20); mi++) {
            String m = dlcMessages.get(mi); noted.append("\n").append(m);
            if (m != null && (m.contains("No ") || m.contains("no ") || m.contains("error") || m.contains("parcial") || m.contains("falló") || m.contains("distinto"))) notedErr = true; // R42
        }
        if (dlcMessages != null && dlcMessages.size() > 20) noted.append("\n… y ").append(dlcMessages.size() - 20).append(" más");
        noteResult(noted.toString(), notedErr); // R40 survives rebuild
        new Handler(Looper.getMainLooper()).post(() -> {
            // (Ronda 9, auditor F - R9-F1.) finish() corre en el hilo de
            // import y el runnable llega por el main looper: si el usuario
            // pulso Atras a mitad del import, la actividad ya esta
            // destruida cuando corre, y launchGame() lanzaria el juego
            // contra su voluntad (misma familia que R8-F2, en el otro
            // sentido: alli era un Toast/dialogo, aqui un startActivity).
            // Sin juego que lanzar: el import ya esta completo
            // (game_root.txt escrito) y el proximo arranque entra directo
            // al juego. (A4-R7-04:) el runnable solo retiene la referencia
            // debil, asi que tampoco es el quien retiene la activity.
            SetupActivity a = sUi == null ? null : sUi.get();
            if (a == null) a = selfRef.get();
            if (a == null || a.isFinishing() || a.isDestroyed()) return;
            a.setBusy(false);
            // Back to the launcher home so the final state is visible:
            // game ready + DLC n/7 with names, then JUGAR.
            a.buildLauncherScreen();
            int n = dlcCount;
            StringBuilder sb = new StringBuilder(a.getString(R.string.game_ready));
            sb.append("\n").append(a.getString(R.string.dlc_summary, n));
            if (dlcMessages != null) for (String m : dlcMessages) sb.append("\n").append(m);
            boolean dlcErr = false; if (dlcMessages != null) for (String m : dlcMessages) if (m != null && (m.contains("No ") || m.contains("no ") || m.contains("error") || m.contains("parcial") || m.contains("falló") || m.contains("distinto"))) dlcErr = true;
            a.status.setTextColor(dlcErr ? COL_ERROR : COL_TURQUOISE); // R32
            a.status.setText(sb.toString());
        });
    }

    /** Append one line to logs/import.txt (included in Compartir ZIP). */
    private static void importMark(Context ctx, String line) {
        try {
            File dir = GameFiles.logsDir(ctx);
            if (!dir.isDirectory() && !dir.mkdirs()) return;
            File imf = new File(dir, "import.txt");
            if (imf.length() > 262144) {
                File prev = new File(dir, "import.prev.txt"); prev.delete();
                if (!imf.renameTo(prev)) imf.delete();
            }
            try (java.io.OutputStreamWriter w = new java.io.OutputStreamWriter(
                    new FileOutputStream(imf, true), java.nio.charset.StandardCharsets.UTF_8)) {
                w.write(System.currentTimeMillis() + " " + line + "\n");
            }
        } catch (Throwable ignored) {
        }
    }

    private void fail(String msg) {
        noteResult(msg == null ? getString(R.string.err_generic) : msg, true);
        SetupActivity target = sUi == null ? null : sUi.get();
        if (target == null) target = this;
        final SetupActivity a = target;
        a.ui.post(() -> {
            // (Caza ronda 7, A4-R7-04.) Same liveness guard as post():
            // the worker's catch reaches here after the activity may
            // have died (Back mid-import); there is no UI left to update.
            if (a.isFinishing() || a.isDestroyed() || a.status == null) return;
            a.setBusy(false);
            a.status.setText(msg == null ? a.getString(R.string.err_generic) : msg);
            a.status.setTextColor(COL_ERROR);
        });
    }

    private String displayName(Uri uri) { return displayName(getContentResolver(), uri); }
    private static String displayName(ContentResolver cr, Uri uri) {
        // (Ronda 7, auditor F — R7-F2.) DISPLAY_NAME puede ser null en
        // algunos providers y getLastPathSegment() tambien (content:// sin
        // segmento final): el null llegaba al estado ("Leyendo null") y a
        // err_not_iso como "%1$s" = "null". Misma familia que R6-F7
        // (GraphicsDialog), en el otro picker. El URI completo no es prosa
        // localizable, asi que vale como ultimo recurso.
        try (Cursor c = cr.query(uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null, SetupActivity.opSignal())) {
            if (c != null && c.moveToFirst()) {
                String name = c.getString(0);
                if (name != null) return name;
            }
        } catch (Exception ignored) { }
        String seg = uri.getLastPathSegment();
        return seg != null ? seg : "archivo";
    }

    private boolean launchGame() {
        gameAlive(); // R36 lazy orphan revalidation
        // R37: never launch over an interrupted delete, even if this
        // process never ran adoption (picker-restored path).
        { // R38 FULL shares applicationId; never launch over half-delete
            File parent = GameFiles.gameDir(this).getParentFile();
            File saveDeleting = new File(parent, "save.deleting");
            // R40 stale save marker with no save left must not brick FULL.
            if (saveDeleting.exists() && !hasSaveData(this) && saveDeleting.delete())
                sSaveDeleteInterrupted = false;
            if (new File(parent, "game.deleting").exists() || saveDeleting.exists()) {
                if (new File(parent, "game.deleting").exists()) sDeleteInterrupted = true;
                if (saveDeleting.exists()) sSaveDeleteInterrupted = true;
                Toast.makeText(this, R.string.delete_interrupted, Toast.LENGTH_LONG).show();
                if (!BuildConfig.FULL) buildLauncherScreen();
                return false;
            }
        }
        try {
            new GraphicsSettings(this).write(this);
        } catch (Exception e) {
            // (Hunt v1.4.6, R-A-M1.) The write failure used to be swallowed
            // and the game launched on a stale settings.txt (or SDK
            // defaults) with no word to anyone. Warn and launch anyway: a
            // stale settings.txt still boots, while refusing to launch
            // would strand a FULL build on an activity with no UI at all.
            Log.w("SetupActivity", "launchGame: settings write failed", e);
            Toast.makeText(this, getString(R.string.err_settings_write,
                    e.getMessage() == null ? e.toString() : e.getMessage()),
                    Toast.LENGTH_LONG).show();
        }
        Intent play = new Intent(this, MainActivity.class);
        play.putExtra("play", true);
        if ((sGuestOrphan && !sMainAlive || sMainAlive && sMainFinishing)
                && !orphanRestartConfirmed) { // R25 never exit mid-teardown
            dialogOpen = true; orphanDialogShown = true; sDialogOwner = new WeakReference<>(this);
            currentDialog = DialogPad.builder(this, R.style.AppDialogTheme)
                    .setMessage(R.string.orphan_restart_confirm)
                    .setPositiveButton(R.string.gfx_restart_now, (d,w) -> {
                        orphanRestartConfirmed = true;
                        boolean launched = launchGame();
                        orphanRestartConfirmed = false; // R32 consume once
                        if (launched) finish();
                        else { playClicked = false; for (Button b : allButtons) b.setEnabled(true); }
                    })
                    .setNegativeButton(android.R.string.cancel, (d,w) -> { if (BuildConfig.FULL) finish(); })
                    .setOnCancelListener(d -> { if (BuildConfig.FULL) finish(); })
                    .setOnDismissListener(d -> { if (currentDialog == d) currentDialog = null; dialogOpen = false; orphanDialogShown = false; playClicked=false; for (Button b: allButtons) b.setEnabled(true); }).show(); // R34/R36 FULL cancel never black screen
            return false;
        }
        if (sGuestOrphan && !sMainAlive) {
            play.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
            startActivity(play); finish(); System.exit(0); return true;
        }
        if (sMainAlive && !sMainFinishing) {
            play.addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT
                    | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            startActivity(play);
            return true;
        }
        if (sGameLaunchedInProcess) {
            // Second game session in this process: SDLActivity would
            // System.exit(0) on recreate. Queue the launch with the
            // system and exit, so the game starts in a fresh process
            // (same pattern as GraphicsDialog.restartGame).
            play.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
            startActivity(play);
            finish();
            System.exit(0);
            return true;
        }
        sGameLaunchedInProcess = true;
        startActivity(play);
        return true;
    }
}
