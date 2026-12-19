package com.rexauto.port;

import android.content.Context;
import android.content.res.AssetFileDescriptor;
import android.content.res.AssetManager;
import android.util.Log;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Stages bundled DLC packages (M1, v1.4.2) before native code starts.
 *
 * Full builds inject the 7 DLC STFS files as APK assets
 * {@code assets/dlc/<content_id>} (see tools/run-release-build-full-v141.sh;
 * the entry name is the STFS header content ID, 40 uppercase hex — NOT the
 * dump filename). This copies each one to {@code <external>/data/dlc/},
 * where the native installer (ColDlcApp::OnPostSetup) picks it up. The copy
 * runs on EVERY launch, but only when the staged file is missing or differs
 * from the asset: a normal launch after the first one copies nothing. A
 * failed copy never blocks the game — the native installer simply skips
 * that package and logs it.
 *
 * Verification (hunt 3, P2-2): a staged file is trusted only when its size
 * AND its MD5 match the asset. Size alone is not enough — a staged file
 * with the right size but wrong bytes (bitrot, tampering) would otherwise
 * be kept forever. The expected MD5s live in {@link #DLC_MD5} and mirror
 * DLC_TABLE in tools/run-release-build-full-v141.sh: keep the two in sync
 * when a package changes. A package whose name is not in the table is
 * verified by size only (forward-compatible with hand-added assets).
 *
 * Cost: the MD5 check reads every staged file once per launch (up to
 * 14.5 MB total, sequential read) on the UI thread — see P2-3. It is the
 * price of catching a corrupt staged copy; the copy itself still only
 * happens when a file is missing or differs.
 *
 * P2-3 (evaluated, not changed): this runs synchronously on the UI thread
 * from PortApp.onCreate, so the first launch copies up to 14.5 MB before
 * the first frame (on modern flash well under the ANR threshold, but real
 * I/O on the main thread). Moving it to a background thread was NOT done:
 * the staging must finish before the native installer scans in
 * OnPostSetup, so a background copy would need a join on the path that
 * starts the runtime (through MainActivity) to prove the ordering — that
 * plumbing is out of scope for this round. The copy cost is first-launch
 * only (later launches copy nothing); the per-launch MD5 read above is
 * the steady-state cost.
 *
 * In normal/dev builds the APK has no {@code assets/dlc/} folder and this
 * is a no-op (one asset listing).
 */
public final class DlcAssets {
    private static final String TAG = "DlcAssets";
    private static final String ASSET_DIR = "dlc";

    // Expected MD5 (lowercase hex) of each bundled DLC package, keyed by
    // asset name (= STFS header content ID). Mirrors DLC_TABLE in
    // tools/run-release-build-full-v141.sh (verified against private/dlc/
    // by binary header parse + MD5, hunt 2 DLC P1-1).
    /** Expected MD5 derived from TABLE (single source, no desync). */
    private static String expectedMd5(String contentId) {
        Info i = infoForContentId(contentId);
        return i == null ? null : i.md5;
    }

    private static boolean isKnownDlc(String contentId) {
        return infoForContentId(contentId) != null;
    }

    // R30: dlc_seal dead code removed; MD5 always.

    private DlcAssets() { }

    /** One known DLC package: content ID, display name, expected MD5. */
    public static final class Info {
        public final String contentId;
        public final String name;
        public final String md5;
        Info(String contentId, String name, String md5) {
            this.contentId = contentId; this.name = name; this.md5 = md5;
        }
    }

    // Display order in the launcher. Content IDs and MD5s verified
    // against the real packages (header parse + MD5); names are the
    // store names shortened as the user asked for them.
    private static final Info[] TABLE = {
        new Info("59AAD9B1F3DD5A03D8EB66466FA476847498EFF4", "Golem's Plight", "a21e628bd06eed90e2529bb1ad25e676"),
        new Info("83FEB636B64A47F8FEC9EA2A55E254DCE89D00C0", "Light", "9ec94e6183ebcc683135a4a56c1cd952"),
        new Info("A199ACED8CEDB007C46061ABA294E05EA2E241EC", "Dark", "55493377f7dfa2413df13c2072f9cde7"),
        new Info("52BFDD521AA72DE41A97B13C656332E79C093DAB", "Stardust", "bb2fbd72ab816b94b24537c27727bc1d"),
        new Info("0811DFC11EC23BE00C74477AC169DA4F77A207C8", "Rough", "ed00afdffad0e25db0c902edd7bbaf4e"),
        new Info("8841A722359BB5191DF248F105C09A57CE9E2619", "Faceted", "4ac8b8f015aa32e284e25f6965b9310f"),
        new Info("10E4CBDC2A9A2F3C60A44FEC0A856A423CC627E4", "Tumbled", "94383465dcace58af95039ff22b090c8"),
    };

    public static List<Info> infos() {
        List<Info> out = new ArrayList<>();
        for (Info i : TABLE) out.add(i);
        return out;
    }

    public static Info infoForContentId(String contentId) {
        if (contentId == null) return null;
        for (Info i : TABLE) if (i.contentId.equalsIgnoreCase(contentId)) return i;
        return null;
    }

    /** Where staged DLC packages live: <external>/data/dlc/. */
    public static File dlcDir(Context ctx) {
        return new File(GameFiles.dataDir(ctx), ASSET_DIR);
    }

    /** Installed means staged with the exact expected MD5, not just
     *  present. R24: MD5 always (no forgeable seal). */
    public static boolean isInstalled(Context ctx, Info info) {
        File f = new File(dlcDir(ctx), info.contentId);
        if (!f.isFile()) return false;
        // R24: size|mtime seal forgeable/bitrot-blind; MD5 always.
        boolean ok = info.md5.equals(md5Of(f));
        return ok;
    }

    /** R32 one-pass snapshot: each DLC hashed at most once. */
    public static final class Snap {
        public final boolean[] present, nativeInstalled;
        public final int presentCount, nativeCount, preparedCount;
        Snap(boolean[] p, boolean[] n) {
            present = p; nativeInstalled = n;
            int pc = 0, nc = 0, pr = 0;
            for (int i = 0; i < p.length; i++) {
                if (p[i]) pc++;
                if (n[i]) nc++; else if (p[i]) pr++;
            }
            presentCount = pc; nativeCount = nc; preparedCount = pr;
        }
    }
    public static Snap snapshot(Context ctx) {
        boolean[] p = new boolean[TABLE.length], n = new boolean[TABLE.length];
        for (int i = 0; i < TABLE.length; i++) {
            if (isRemoved(ctx, TABLE[i].contentId)) continue;
            n[i] = isNativeInstalled(ctx, TABLE[i].contentId);
            p[i] = n[i] || isInstalled(ctx, TABLE[i]);
        }
        return new Snap(p, n);
    }
    public static int installedCount(Context ctx) {
        int n = 0;
        for (Info i : TABLE) if (isInstalled(ctx, i)) n++;
        return n;
    }

    /** Remove staged AND native-installed copies. R6: relying on the
     *  native prune lied when col_auto_install_dlc=false (early return,
     *  no prune): success was announced while the DLC stayed playable.
     *  The explicit user order wins regardless of auto-install. */
    public static File tombstoneDir(Context ctx) {
        return new File(GameFiles.rootDirPublic(ctx), "dlc-removed");
    }
    public static java.util.List<String> knownContentIds() {
        java.util.List<String> out = new ArrayList<>();
        for (Info i : TABLE) out.add(i.contentId);
        return out;
    }
    public static boolean markRemoved(Context ctx, String contentId) {
        try {
            File td = tombstoneDir(ctx);
            if (!td.isDirectory() && !td.mkdirs()) return false;
            File t = new File(td, contentId.toUpperCase(java.util.Locale.US));
            try (java.io.FileOutputStream fos = new java.io.FileOutputStream(t)) {
                fos.write(1); fos.flush(); fos.getFD().sync();
            }
            return t.isFile();
        } catch (Exception e) { return false; }
    }
    public static boolean isRemoved(Context ctx, String contentId) {
        return new File(tombstoneDir(ctx), contentId.toUpperCase(java.util.Locale.US)).isFile();
    }
    public static boolean clearRemoved(Context ctx, String contentId) {
        File t = new File(tombstoneDir(ctx), contentId.toUpperCase(java.util.Locale.US));
        if (t.exists() && !t.delete()) return false;
        return !t.exists();
    }
    public static File nativeInstalledDir(Context ctx, String contentId) {
        String tid = BuildConfig.TITLE_ID.toUpperCase(java.util.Locale.US);
        return new File(GameFiles.dataDir(ctx),
                "0000000000000000/" + tid + "/00000002/" + contentId.toUpperCase(java.util.Locale.US));
    }
    public static File nativeHeader(Context ctx, String contentId) {
        String tid = BuildConfig.TITLE_ID.toUpperCase(java.util.Locale.US);
        return new File(GameFiles.dataDir(ctx),
                "0000000000000000/" + tid + "/Headers/00000002/"
                        + contentId.toUpperCase(java.util.Locale.US) + ".header");
    }
    public static boolean isNativeInstalled(Context ctx, String contentId) {
        // R9: a lone .header is a half-finished native install, not a
        // playable DLC; it only makes the id removable (below).
        File d = nativeInstalledDir(ctx, contentId);
        if (!d.isDirectory()) return false;
        File hdr = nativeHeader(ctx, contentId);
        if (!hdr.isFile() || hdr.length() != 340) return false; // R31 native header is exactly 340 B
        return hasPayload(d, 0);
    }
    private static boolean hasPayload(File d, int depth) {
        if (depth > 8) return false;
        File[] kids = d.listFiles();
        if (kids == null) return false;
        for (File k : kids) {
            if (k.isFile() && k.length() > 0
                    && !k.getName().equalsIgnoreCase("__thumbnail.png")) return true;
            if (k.isDirectory() && hasPayload(k, depth + 1)) return true;
        }
        return false;
    }
    /** One count for card, summaries and removes (R9). */
    public static int presentCount(Context ctx) {
        int n = 0;
        for (Info i : TABLE) if (isPresent(ctx, i)) n++;
        return n;
    }
    /** R15: staged-only (not native-installed) count, for honest text. */
    public static int preparedCount(Context ctx) {
        int n = 0;
        for (Info i : TABLE)
            if (!isRemoved(ctx, i.contentId) && !isNativeInstalled(ctx, i.contentId)
                    && isInstalled(ctx, i)) n++;
        return n;
    }
    public static int nativeCount(Context ctx) {
        int n = 0;
        for (Info i : TABLE)
            if (!isRemoved(ctx, i.contentId) && isNativeInstalled(ctx, i.contentId)) n++;
        return n;
    }
    /** Present = playable now or installable at boot; tombstoned staged does not count. */
    public static boolean isPresent(Context ctx, Info info) {
        if (isRemoved(ctx, info.contentId)) return false;
        return isNativeInstalled(ctx, info.contentId) || isInstalled(ctx, info);
    }
    public static boolean anyRemovable(Context ctx) {
        for (Info i : TABLE) if (isRemovable(ctx, i.contentId)) return true;
        return false;
    }
    public static boolean isRemovable(Context ctx, String contentId) {
        File[] staged = dlcDir(ctx).listFiles();
        if (staged != null) for (File k : staged)
            if (k.getName().equalsIgnoreCase(contentId)) return true;
        return new File(dlcDir(ctx), contentId.toUpperCase(java.util.Locale.US)).exists()
                || isNativeInstalled(ctx, contentId)
                || nativeHeader(ctx, contentId).exists()
                || nativeInstalledDir(ctx, contentId).exists();
    }
    /** Unknown 40-hex DLC ids present staged or native-installed, for removal. */
    public static java.util.List<String> unknownPresentIds(Context ctx) {
        java.util.TreeSet<String> out = new java.util.TreeSet<>();
        File[] staged = dlcDir(ctx).listFiles();
        if (staged != null) for (File f : staged)
            if (f.getName().matches("[0-9A-Fa-f]{40}") && infoForContentId(f.getName()) == null)
                out.add(f.getName().toUpperCase(java.util.Locale.US));
        String tid = BuildConfig.TITLE_ID.toUpperCase(java.util.Locale.US);
        File dir = new File(GameFiles.dataDir(ctx), "0000000000000000/" + tid + "/00000002");
        File[] kids = dir.listFiles();
        if (kids != null) for (File f : kids)
            if (f.getName().matches("[0-9A-Fa-f]{40}") && infoForContentId(f.getName()) == null)
                out.add(f.getName().toUpperCase(java.util.Locale.US));
        File hdir = new File(GameFiles.dataDir(ctx), "0000000000000000/" + tid + "/Headers/00000002");
        File[] hs = hdir.listFiles();
        if (hs != null) for (File f : hs) {
            String n = f.getName();
            if (n.toLowerCase(java.util.Locale.US).endsWith(".header")) {
                String id = n.substring(0, n.length() - 7);
                if (id.matches("[0-9A-Fa-f]{40}") && infoForContentId(id) == null)
                    out.add(id.toUpperCase(java.util.Locale.US));
            }
        }
        return new java.util.ArrayList<>(out);
    }
    public static boolean remove(Context ctx, Info info) {
        return removeByContentId(ctx, info.contentId);
    }
    public static boolean removeByContentId(Context ctx, String contentIdRaw) {
        String contentId = contentIdRaw.toUpperCase(java.util.Locale.US);
        // R8: tombstone is part of success, durable before deleting.
        try {
            File td = tombstoneDir(ctx);
            if (!td.isDirectory() && !td.mkdirs()) return false;
            File t = new File(td, contentId);
            try (java.io.FileOutputStream fos = new java.io.FileOutputStream(t)) {
                fos.write(1); fos.flush(); fos.getFD().sync();
            }
            if (!t.isFile()) return false;
        } catch (Exception e) { return false; }
        File f = new File(dlcDir(ctx), contentId);
        boolean ok = !f.exists() || f.delete();
        // R10: lowercase variants must not survive a reported success.
        File[] stagedKids = dlcDir(ctx).listFiles();
        if (stagedKids == null && dlcDir(ctx).isDirectory()) ok = false; // R31 unknown != success
        if (stagedKids != null) for (File k : stagedKids)
            if (k.getName().equalsIgnoreCase(contentId)
                    || k.getName().equalsIgnoreCase(contentId + ".tmp")
                    || k.getName().equalsIgnoreCase(contentId + ".prev")
                    || k.getName().equalsIgnoreCase(contentId + ".part"))
                ok &= !k.exists() || k.delete();
        new File(dlcDir(ctx), contentId + ".tmp").delete();
        new File(dlcDir(ctx), contentId + ".prev").delete();
        File installed = nativeInstalledDir(ctx, contentId);
        File header = nativeHeader(ctx, contentId);
        ok &= deleteTree(installed);
        ok &= !header.exists() || header.delete();
        File instParent = installed.getParentFile();
        File[] instKids = instParent == null ? null : instParent.listFiles();
        if (instKids == null && instParent != null && instParent.isDirectory()) ok = false;
        if (instKids != null) for (File k : instKids)
            if (k.getName().equalsIgnoreCase(contentId)) ok &= deleteTree(k);
        File headParent = header.getParentFile();
        File[] headKids = headParent == null ? null : headParent.listFiles();
        if (headKids == null && headParent != null && headParent.isDirectory()) ok = false;
        if (headKids != null) for (File k : headKids)
            if (k.getName().equalsIgnoreCase(contentId + ".header"))
                ok &= !k.exists() || k.delete();
        return ok && !f.exists() && !installed.exists() && !header.exists()
                && isRemoved(ctx, contentId);
    }
    private static boolean deleteTree(File f) {
        // R39: broken symlink: exists() false but the link remains.
        if (f == null) return true;
        if (!f.exists() && !java.nio.file.Files.isSymbolicLink(f.toPath())) return true;
        boolean ok = true;
        boolean link = java.nio.file.Files.isSymbolicLink(f.toPath());
        File[] kids = !link && f.isDirectory() ? f.listFiles() : null;
        if (!link && f.isDirectory() && kids == null) return false; // R31
        if (kids != null) for (File k : kids) ok &= deleteTree(k);
        return f.delete() && ok;
    }

    public static String md5Hex(File file) { return md5Of(file); }

    /** MD5 with import-cancellation checkpoints between chunks. */
    public static String md5HexCancellable(File file) {
        if (file.length() > 64L * 1024 * 1024) return null; // R29 hash cap
        try (InputStream in = new FileInputStream(file)) {
            MessageDigest md = MessageDigest.getInstance("MD5");
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) != -1) {
                IsoExtractor.checkCancelled(); SetupActivity.touchOp();
                md.update(buf, 0, n);
            }
            StringBuilder hex = new StringBuilder(32);
            for (byte b : md.digest()) {
                hex.append(Character.forDigit((b >> 4) & 0xF, 16));
                hex.append(Character.forDigit(b & 0xF, 16));
            }
            return hex.toString();
        } catch (java.io.IOException | NoSuchAlgorithmException e) {
            return null;
        }
    }

    /** MD5 (lowercase hex) of a file, or null if it cannot be read. */
    private static String md5Of(File file) {
        if (file.length() > 64L * 1024 * 1024) return null; // R29 hash cap
        try (InputStream in = new FileInputStream(file)) {
            return md5OfStream(in, false);
        } catch (IOException e) {
            return null;
        }
    }

    /** MD5 (lowercase hex) of an already-open stream, or null on failure. */
    private static String md5OfStream(InputStream in, boolean cancellable) {
        try {
            MessageDigest md = MessageDigest.getInstance("MD5");
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) != -1) {
                if (cancellable) IsoExtractor.checkCancelled();
                SetupActivity.touchOp(); // R42 heartbeat even non-cancellable counts
                md.update(buf, 0, n);
            }
            StringBuilder hex = new StringBuilder(32);
            for (byte b : md.digest()) {
                hex.append(Character.forDigit((b >> 4) & 0xF, 16));
                hex.append(Character.forDigit(b & 0xF, 16));
            }
            return hex.toString();
        } catch (IOException | NoSuchAlgorithmException e) {
            return null;
        }
    }

    public static void ensureStaged(Context ctx) {
        AssetManager assets = ctx.getAssets();
        String[] names;
        try {
            names = assets.list(ASSET_DIR);
        } catch (IOException e) {
            Log.w(TAG, "no se pudo listar los DLC: " + e);
            return;
        }
        if (names == null || names.length == 0) {
            return;
        }

        // R4-F3: this loop only visits the assets that ARE in the APK, so
        // a DLC that is missing from assets/dlc/ entirely was skipped in
        // silence -- the build script's N_DLC == 7 check catches a bad
        // build, but a hand-built or repacked APK with one asset dropped
        // would just play without that DLC and log nothing. Warn for every
        // expected content ID that is not among the assets. (Only when at
        // least one asset exists: dev builds have no assets/dlc/ at all
        // and must stay silent.)
        // R5-F3: only warn on FULL builds. A dev build may legitimately
        // stage a SUBSET of the DLC assets for testing (the zero-assets
        // case already returns above); warning for the missing ones would
        // be a false positive in logcat. A FULL build must ship all 7
        // (the build script enforces N_DLC == 7), so a missing asset there
        // is always a repack/hand-build error worth warning about.
        if (BuildConfig.FULL) {
            for (Info info : TABLE) {
                String expected = info.contentId;
                boolean found = false;
                for (String name : names) {
                    if (expected.equalsIgnoreCase(name)) { // R41
                        found = true;
                        break;
                    }
                }
                if (!found) {
                    Log.w(TAG, "DLC esperado ausente en assets/dlc/: " + expected);
                }
            }
        }

        File dlcDir = dlcDir(ctx);
        if (!dlcDir.isDirectory() && !dlcDir.mkdirs()) {
            Log.w(TAG, "no se pudo crear " + dlcDir);
            return;
        }

        // (Ronda 8, auditor E — R8-E2, mitad Java de la poda R5-F2.) Un
        // DLC quitado del build quedaba instalado para siempre:
        // ensureStaged solo itera los assets PRESENTES, asi que el
        // staged del DLC quitado seguia en <external>/data/dlc/ y el
        // instalador nativo lo seguia viendo como fuente en cada
        // lanzamiento. En builds FULL la lista de assets es
        // autoritativa: borrar el staged de todo DLC conocido (nombre
        // en DLC_MD5) que ya no este entre los assets. Solo nombres
        // conocidos: un DLC puesto a mano (nombre fuera de DLC_MD5)
        // no se toca nunca. En DEV no se hace nada (el early-return
        // de 0 assets de arriba ya salio; un DEV con assets parciales
        // es un build de pruebas y sus staged se quedan). El .tmp
        // huerfano del mismo nombre se borra tambien. La mitad nativa
        // (col_dlc_installer.cpp) poda despues el dir instalado cuya
        // fuente ya no existe.
        if (BuildConfig.FULL) {
            File[] staged = dlcDir.listFiles();
            if (staged != null) {
                for (File f : staged) {
                    String n = f.getName();
                    boolean inAssets = false;
                    for (String a : names) {
                        if (a.equalsIgnoreCase(n)) { inAssets = true; break; } // R41
                    }
                    if (isKnownDlc(n) && !inAssets && f.isFile()) {
                        Log.i(TAG, "DLC quitado del build, borrando staged: " + n);
                        f.delete();
                        new File(dlcDir, n + ".tmp").delete();
                    }
                }
            }
        }

        for (String name : names) {
            if (expectedMd5(name) == null) { Log.w(TAG, "DLC asset desconocido ignorado: " + name); continue; }
            if (isRemoved(ctx, name)) continue;
            String assetPath = ASSET_DIR + "/" + name;
            // R41: staged name is canonical uppercase content id.
            File dest = new File(dlcDir, infoForContentId(name).contentId);
            // R32: a directory with the package name blocked staging
            // forever (rename always failed, log only). Apart it.
            if (dest.isDirectory()) {
                File apart = new File(dlcDir, name + ".corrupt-dir");
                if (apart.exists()) apart = new File(dlcDir, name + ".corrupt-dir-" + java.util.UUID.randomUUID());
                if (!dest.renameTo(apart))
                    Log.w(TAG, "DLC dest es directorio y no se pudo apartar: " + name);
            }
            try {
                // Size check: skip the copy when the staged file already
                // matches the asset. openFd only works on STORED assets
                // (ours are injected STORED); if it fails, fall back to
                // copy-if-missing (see the assetLen < 0 branch below).
                long assetLen = -1;
                try (AssetFileDescriptor fd = assets.openFd(assetPath)) {
                    assetLen = fd.getLength();
                } catch (IOException ignored) {
                    // Compressed asset: cannot verify size, keep any copy.
                }
                String expectedMd5 = expectedMd5(name);
                if (dest.isFile() && assetLen >= 0 && dest.length() == assetLen) {
                    // Hunt 3, P2-2: size alone is not enough. A staged
                    // file with the right size but wrong bytes is
                    // re-copied from the asset instead of kept forever.
                    // Unknown names (not in DLC_MD5) are trusted by size.
                    if (expectedMd5 == null) {
                        continue;
                    }
                    if (expectedMd5.equals(md5Of(dest))) {
                        continue;
                    }
                    Log.w(TAG, "DLC con MD5 distinto, re-copiando: " + name);
                }
                if (dest.isFile() && assetLen < 0) {
                    // (Ronda 7, auditor E — R7-E4.) Compressed asset
                    // (openFd failed): the length is unknown, so size
                    // cannot be checked — but the BYTES can: stream the
                    // asset and compare its MD5 with the staged copy
                    // instead of keeping the copy unverified. El código
                    // anterior guardaba CUALQUIER copia existente aquí,
                    // así que en una APK reempaquetada o construida a
                    // mano con assets/dlc/ comprimidos un DLC staged
                    // obsoleto o corrupto se quedaba para siempre en
                    // silencio. Nuestros builds inyectan assets STORED,
                    // así que esta rama no debería dispararse ahí; cuando
                    // dispara, un MD5 igual sigue saltando la copia y un
                    // MD5 distinto cae a la copia de abajo (que
                    // re-verifica la copia fresca antes del rename).
                    // Nombres desconocidos (fuera de DLC_MD5) no tienen
                    // MD5 de referencia y conservan el comportamiento
                    // anterior.
                    if (expectedMd5 == null) {
                        continue;
                    }
                    // R33: compare staged only against expected table MD5;
                    // asset==staged corrupt pair must not be kept.
                    if (expectedMd5.equals(md5Of(dest))) {
                        continue;
                    }
                    // Mismatch (o asset ilegible): caer a la copia de
                    // abajo, que falla en voz alta en vez de fiarse de
                    // la copia staged.
                }
                // Copy via a temp file + rename: a launch killed mid-copy
                // must not leave a truncated package behind.
                File tmp = new File(dlcDir, name + ".tmp");
                try { if (java.nio.file.Files.isSymbolicLink(tmp.toPath())) tmp.delete(); } catch (Exception ignored) {}
                if (tmp.isDirectory()) {
                    File apartTmp = new File(dlcDir, name + ".tmp.corrupt-dir-" + java.util.UUID.randomUUID());
                    if (!tmp.renameTo(apartTmp)) { Log.w(TAG, "DLC tmp es directorio: " + name); continue; }
                }
                if (assetLen > 64L*1024*1024 || dlcDir.getUsableSpace() < Math.max(assetLen,0) + 16L*1024*1024) { Log.w(TAG,"DLC sin espacio o demasiado grande: "+name); continue; }
                try (InputStream in = assets.open(assetPath);
                     FileOutputStream out = new FileOutputStream(tmp)) {
                    byte[] buf = new byte[65536];
                    int n; long copied = 0;
                    while ((n = in.read(buf)) != -1) {
                        copied += n;
                        if (copied > 64L*1024*1024) throw new IOException("DLC asset too large");
                        out.write(buf, 0, n);
                    }
                    out.flush(); out.getFD().sync();
                }
                // Hunt 3, P2-2: verify the fresh copy before it becomes
                // the staged file. A bad asset (wrong bytes injected at
                // build time) must never be renamed into place.
                if (expectedMd5 != null && !expectedMd5.equals(md5Of(tmp))) {
                    tmp.delete();
                    Log.w(TAG, "DLC copiado con MD5 distinto, descartado: " + name);
                    continue;
                }
                if (!tmp.renameTo(dest)) {
                    // Hunt 3, P2-2: the old fallback re-copied overwriting
                    // in place, which can leave a truncated package if
                    // the launch dies mid-copy — the exact failure the
                    // .tmp+rename design exists to avoid. Never do that:
                    // delete both files and fail this package with a
                    // warning. The destination here is missing or known
                    // bad (a good staged file would have been skipped
                    // above), so deleting it loses nothing. The next
                    // launch retries from the asset; the game is never
                    // blocked.
                    tmp.delete();
                    dest.delete();
                    Log.w(TAG, "no se pudo instalar el DLC (rename fallido): " + name);
                    continue;
                }
                Log.i(TAG, "DLC preparado: " + name);
            } catch (IOException e) {
                // F-round2 (F8): a copy killed by an I/O error (disk full,
                // storage yanked) left a stale <name>.tmp behind -- the
                // next launch overwrote it, but delete it now so a
                // half-written package never lingers on disk. Deleting a
                // non-existent file is a no-op, so this is also safe when
                // the failure happened before the copy started.
                new File(dlcDir, name + ".tmp").delete();
                Log.w(TAG, "no se pudo preparar el DLC " + name + ": " + e);
            }
        }
    }
}
