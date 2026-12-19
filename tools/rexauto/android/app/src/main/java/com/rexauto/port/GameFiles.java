package com.rexauto.port;

import android.content.Context;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;

/** Where the game lives, what this APK was built for, and how to tell them apart. */
public final class GameFiles {
    private GameFiles() { }

    /**
     * Marker written as the first line of game_root.txt by full (official-
     * port) builds: the game is NOT extracted anywhere — it is read from
     * the game.stfs asset inside the APK (see StfsAsset). The native side
     * reads the same marker from game_root.txt. Format: {@code asset:<name>}.
     */
    public static final String ASSET_PREFIX = "asset:";

    /** Pinned storage root: external availability must not split the
     *  install across two roots between launches. First choice wins;
     *  if the other root already holds a config and the pinned one
     *  does not, adopt the root with the install. */
    private static File sRoot;
    private static synchronized File rootDir(Context ctx) {
        if (sRoot != null) return sRoot;
        File ext = ctx.getExternalFilesDir(null);
        File internal = ctx.getFilesDir();
        android.content.SharedPreferences prefs =
                ctx.getSharedPreferences("storage_root", Context.MODE_PRIVATE);
        String pinned = prefs.getString("root", null);
        if (pinned != null) {
            File pin = new File(pinned);
            boolean current = pin.equals(ext) || pin.equals(internal);
            // R6: a pin that is no longer a current root (adoptable SD
            // removed/moved) must not strand Java on a dead path while
            // native uses the primary. Keep it only while current, or
            // while it still holds the install and the current roots
            // do not.
            if (current || (new File(pin, "game_root.txt").isFile()
                    && (ext == null || !new File(ext, "game_root.txt").isFile())
                    && !new File(internal, "game_root.txt").isFile())) {
                sRoot = pin; return sRoot;
            }
        }
        // Never pin internal merely because external was briefly
        // unmounted on first launch: native reads external. Prefer the
        // root already holding an install; else external when present.
        File chosen;
        if (ext != null && new File(ext, "game_root.txt").isFile()) chosen = ext;
        else if (new File(internal, "game_root.txt").isFile()) chosen = internal;
        else chosen = ext != null ? ext : internal;
        if (ext != null || chosen.equals(internal)
                && new File(internal, "game_root.txt").isFile()) {
            if (!prefs.edit().putString("root", chosen.getAbsolutePath()).commit()) {
                android.util.Log.w("GameFiles", "storage root pin commit failed");
                // R31: native still reads the old pin; never split roots.
                // R32: reuse old pin only if still a current root or
                // holding the install; a rejected dead pin must not win.
                if (pinned != null && new File(pinned).isDirectory()
                        && (new File(pinned).equals(ext) || new File(pinned).equals(internal)
                            || new File(pinned, "game_root.txt").isFile())) {
                    sRoot = new File(pinned); return sRoot;
                }
                return chosen; // uncached: retry pin next resolve
            }
        }
        // R21: never cache an unpinned internal fallback; external may mount later and split Java/native roots.
        if (ext == null && chosen.equals(internal) && !new File(internal, "game_root.txt").isFile()) return chosen;
        sRoot = chosen;
        return sRoot;
    }

    public static File rootDirPublic(Context ctx) { return rootDir(ctx); }
    public static File logsDir(Context ctx) { return new File(rootDir(ctx), "logs"); }

    // Completeness manifest (R6): real bundle names + size floors at
    // roughly half the verified copy + IPK magic. A truncated xex with
    // a dummy .ipk can no longer pass and destroy the good install.
    private static final Object[][] BUNDLES = {
        {"child_of_light_x360.ipk", 657326247L},
        {"bundle_x360.ipk", 171342603L},
        {"persistentloading_x360.ipk", 6208125L},
        {"fullLogic_x360.ipk", 2588008L},
    };
    /** Manifest floors shared by disk dirs and STFS table preflight. */
    public static boolean manifestOk(java.util.Map<String, Long> sizes) {
        Long xex = null;
        for (java.util.Map.Entry<String, Long> e : sizes.entrySet())
            if (e.getKey().equalsIgnoreCase("default.xex"))
                xex = xex == null ? e.getValue() : Math.min(xex, e.getValue()); // R30 worst dup
        if (xex == null || xex < 14036992L) return false;
        // R20: rank-complete must include loose payloads when the
        // table lists them; unknown paths stay unknown, not absent.
        for (java.util.Map.Entry<String, Long> e : sizes.entrySet()) {
            String k = e.getKey().toLowerCase(java.util.Locale.US);
            if (k.endsWith("sounds_sfx.pck") && e.getValue() < 412957574L) return false;
            if (k.endsWith("r01_cin010_cs_intro_bink.wmv") && e.getValue() < 73892889L) return false;
        }
        for (Object[] b : BUNDLES) {
            Long v = null;
            for (java.util.Map.Entry<String, Long> e : sizes.entrySet())
                if (e.getKey().equalsIgnoreCase((String) b[0]))
                    v = v == null ? e.getValue() : Math.min(v, e.getValue());
            if (v == null || v < (Long) b[1]) return false;
        }
        return true;
    }
    private static File childIgnoreCase(File dir, String name) {
        File direct = new File(dir, name);
        if (direct.exists()) return direct;
        File[] kids = dir.listFiles();
        if (kids != null) for (File k : kids)
            if (k.getName().equalsIgnoreCase(name)) return k;
        return direct;
    }
    private static File pathIgnoreCase(File dir, String path) {
        File cur = dir;
        for (String part : path.split("/")) cur = childIgnoreCase(cur, part);
        return cur;
    }
    public static boolean isCompleteGameDir(File dir) {
        if (dir == null || !dir.isDirectory()) return false;
        File xex = childIgnoreCase(dir, "default.xex");
        if (!xex.isFile() || xex.length() < 14036992L) return false;
        String tid = xexTitleId(xex);
        if (tid == null || !tid.equalsIgnoreCase(BuildConfig.TITLE_ID)) return false;
        File[] kids = dir.listFiles();
        if (kids == null) return false;
        for (Object[] b : BUNDLES) {
            File found = null;
            for (File k : kids) if (k.isFile()
                    && k.getName().equalsIgnoreCase((String) b[0])) {
                // R30: exact name wins; else smallest (worst) variant.
                if (k.getName().equals((String) b[0])) { found = k; break; }
                if (found == null || k.length() < found.length()) found = k;
            }
            if (found == null || found.length() < (Long) b[1] || !hasIpkMagic(found))
                return false;
        }
        // R19: loose payloads are part of completeness; a folder with
        // only bundles truncated/missing sound or intro is not ready.
        File sfx = pathIgnoreCase(dir, "sound/wwisebanks/x360/sounds_sfx.pck");
        File intro = pathIgnoreCase(dir, "world/common/movie/r01_cin010_cs_intro_bink.wmv");
        if (!sfx.isFile() || sfx.length() < 412957574L) return false;
        if (!intro.isFile() || intro.length() < 73892889L) return false;
        return true;
    }
    private static boolean hasIpkMagic(File f) {
        try (FileInputStream in = new FileInputStream(f)) {
            byte[] h = new byte[4]; int n = 0, r;
            while (n < 4 && (r = in.read(h, n, 4 - n)) > 0) n += r;
            return n == 4 && h[0] == 0x50 && h[1] == (byte) 0xEC
                    && h[2] == 0x12 && h[3] == (byte) 0xBA;
        } catch (IOException e) { return false; }
    }
    /** Score for candidate choice: complete dirs always beat partial. */
    public static long completenessScore(File dir) {
        if (dir == null) return -1;
        if (isCompleteGameDir(dir)) return Long.MAX_VALUE / 2;
        File xex = childIgnoreCase(dir, "default.xex");
        long s = xex.isFile() ? Math.min(xex.length(), 16L << 20) : 0;
        File[] kids = dir.listFiles();
        if (kids != null) for (File k : kids) if (k.isFile()
                && k.getName().toLowerCase(java.util.Locale.US).endsWith(".ipk"))
            s += Math.min(k.length(), 64L << 20);
        return s;
    }

    /** Folder the app extracts into / reads from: Android/data/<pkg>/files/game */
    public static File gameDir(Context ctx) {
        return new File(rootDir(ctx), "game");
    }

    /** User data: saves, installed DLC and the shader cache (<external>/data). */
    public static File dataDir(Context ctx) {
        return new File(rootDir(ctx), "data");
    }

    public static File configFile(Context ctx) {
        return new File(rootDir(ctx), "game_root.txt");
    }

    public static File settingsFile(Context ctx) {
        return new File(rootDir(ctx), "settings.txt");
    }

    public static String configuredGameRoot(Context ctx) {
        try {
            File config = configFile(ctx);
            if (!config.isFile()) return null;
            byte[] bytes = new byte[(int) Math.min(config.length(), 8192)];
            // (Hunt v1.4.6, R-A-B4.) A single read() may return short, and
            // new String(bytes) decoded the whole buffer (zeros included)
            // with the platform charset: loop to EOF and decode only the
            // bytes actually read, as UTF-8.
            int n = 0, r;
            try (FileInputStream in = new FileInputStream(config)) {
                while (n < bytes.length && (r = in.read(bytes, n, bytes.length - n)) > 0) n += r;
            }
            if (n <= 0) return null;
            String line = new String(bytes, 0, n, StandardCharsets.UTF_8).split("\n", 2)[0].trim();
            return line.isEmpty() ? null : line;
        } catch (Exception e) {
            return null;
        }
    }

    public static boolean hasValidGameRoot(Context ctx) {
        String root = configuredGameRoot(ctx);
        if (root == null) return false;
        if (root.startsWith(ASSET_PREFIX)) {
            // Full build: the game lives inside the APK as an asset, not in
            // a folder. Valid when the named asset is actually in the APK
            // AND its fd reached native code in this process (PortApp hands
            // it over in onCreate). If the handover failed the asset exists
            // but the game cannot start from it: report "no valid root" so
            // SetupActivity falls back to the import picker instead of
            // launching SDL into a certain failure on every tap.
            String name = root.substring(ASSET_PREFIX.length()).trim();
            if (name.isEmpty()) return false;
            try {
                for (String n : ctx.getAssets().list("")) {
                    if (name.equals(n)) return StfsAsset.isHandedOver();
                }
            } catch (Exception ignored) {
            }
            return false;
        }
        if (!isCompleteGameDir(new File(root))) return false;
        // (Hunt v1.4.6 ronda 4, A4-R4-02.) Existence alone declared a
        // half-imported folder valid: a failed import that already wrote
        // default.xex (even truncated) booted straight into a broken game
        // with no re-import UI reachable. Reuse the header read finish()
        // already trusts: a valid XEX2 header with a title-ID entry must
        // parse, not just exist. Reads at most 16 KiB. The asset: branch
        // above is untouched.
        return true;
    }

    /** True when game_root.txt points at a bundled asset instead of a folder. */
    public static boolean isAssetRoot(Context ctx) {
        String root = configuredGameRoot(ctx);
        return root != null && root.startsWith(ASSET_PREFIX);
    }

    /** Asset name from an asset game root ({@code asset:game.stfs} -> {@code game.stfs}), or null. */
    public static String assetName(Context ctx) {
        String root = configuredGameRoot(ctx);
        if (root == null || !root.startsWith(ASSET_PREFIX)) return null;
        String name = root.substring(ASSET_PREFIX.length()).trim();
        return name.isEmpty() ? null : name;
    }

    /** Title ID (8 hex chars) from a XEX2 header, or null. Mirrors extract.py. */
    public static String xexTitleId(InputStream in) {
        try {
            byte[] head = new byte[0x4000];
            int got = 0, n;
            while (got < head.length && (n = in.read(head, got, head.length - got)) > 0) got += n;
            if (got < 0x18 || head[0] != 'X' || head[1] != 'E' || head[2] != 'X' || head[3] != '2') return null;
            ByteBuffer b = ByteBuffer.wrap(head, 0, got).order(ByteOrder.BIG_ENDIAN);
            int cnt = b.getInt(0x14);
            if (cnt < 0 || cnt > 4096) return null;
            for (int i = 0; i < cnt && 0x18 + i * 8 + 8 <= got; i++) {
                int key = b.getInt(0x18 + i * 8), val = b.getInt(0x1C + i * 8);
                if (key == 0x00040006 && val >= 0 && val <= got - 0x10) {
                    return String.format("%08X", b.getInt(val + 0x0C));
                }
            }
        } catch (IOException ignored) {
        }
        return null;
    }

    public static String xexTitleId(File xex) {
        try (FileInputStream in = new FileInputStream(xex)) {
            return xexTitleId(in);
        } catch (IOException e) {
            return null;
        }
    }
}
