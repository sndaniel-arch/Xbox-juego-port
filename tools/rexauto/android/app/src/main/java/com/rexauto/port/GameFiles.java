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

    /** Folder the app extracts into / reads from: Android/data/<pkg>/files/game */
    public static File gameDir(Context ctx) {
        File ext = ctx.getExternalFilesDir(null);
        return new File(ext != null ? ext : ctx.getFilesDir(), "game");
    }

    /** User data: saves, installed DLC and the shader cache (<external>/data). */
    public static File dataDir(Context ctx) {
        File ext = ctx.getExternalFilesDir(null);
        return new File(ext != null ? ext : ctx.getFilesDir(), "data");
    }

    public static File configFile(Context ctx) {
        File ext = ctx.getExternalFilesDir(null);
        return new File(ext != null ? ext : ctx.getFilesDir(), "game_root.txt");
    }

    public static File settingsFile(Context ctx) {
        File ext = ctx.getExternalFilesDir(null);
        return new File(ext != null ? ext : ctx.getFilesDir(), "settings.txt");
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
        File xex = new File(root, "default.xex");
        if (!xex.isFile()) return false;
        // A lone default.xex is not the game: the data bundles must be
        // there too, and it must be this title.
        String tid = xexTitleId(xex);
        if (tid == null || !tid.equalsIgnoreCase(BuildConfig.TITLE_ID)) return false;
        File[] kids = new File(root).listFiles();
        boolean hasIpk = false;
        if (kids != null) for (File k : kids)
            if (k.isFile() && k.getName().toLowerCase(java.util.Locale.US).endsWith(".ipk")) hasIpk = true;
        if (!hasIpk) return false;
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
