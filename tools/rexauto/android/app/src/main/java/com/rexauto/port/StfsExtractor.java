package com.rexauto.port;

import android.content.ContentResolver;
import android.database.Cursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.DocumentsContract;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.channels.FileChannel;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.security.MessageDigest;
import java.util.ArrayDeque;
import java.util.BitSet;

/**
 * Xbox 360 CON / LIVE / PIRS packages - Java port of rexauto's extract.py:
 * <ul>
 *   <li><b>STFS</b> (XBLA titles, title updates, DLC): a block-chained file
 *       system with a file table; extracted entry by entry.</li>
 *   <li><b>SVOD / Games on Demand</b>: a GDFX disc split across
 *       {@code <header>.data/Data0000..} fragments with hash tables interleaved;
 *       exposed as an {@link IsoExtractor.SectorSource} so the ISO code path
 *       does the actual extraction.</li>
 * </ul>
 * Everything is read through SAF ParcelFileDescriptors, so it works on picked
 * files and folders without any storage permission.
 */
public final class StfsExtractor {
    private static final int BLOCK = 0x1000;
    private static final int[] L = {170, 28900, 4913000};
    private static final int END = 0xFFFFFF;

    public static final int VOLUME_STFS = 0;
    public static final int VOLUME_SVOD = 1;

    /** Reads the first 0x400 bytes and tells whether this is a CON/LIVE/PIRS package. Returns null when it is not a package. */
    public static ByteBuffer readHeader(FileChannel ch) throws IOException {
        if (ch.size() < 0x400) return null;
        ByteBuffer h = ByteBuffer.allocate(0x400).order(ByteOrder.BIG_ENDIAN);
        // (Hunt v1.4.6 ronda 8, A4-R8-03.) Misma familia que A4-R7-05
        // (magicAt): el break en lectura corta y el return null
        // posterior no distinguian "no es un paquete" de "paquete
        // truncado" -- un STFS/GoD truncado (o un provider SAF que
        // entrega menos bytes de los que size() promete) caia en
        // importPackage como null y terminaba en err_not_iso, el
        // mensaje equivocado. Una lectura corta aqui es un paquete
        // truncado: tirar con el motivo real, que importPackage
        // propaga hasta fail() (SetupActivity). El guard de tamano de
        // arriba se queda como null, igual que el de magicAt: un
        // fichero que por su propio tamano no llega a 0x400 no puede
        // ser un paquete. El chequeo de limit() posterior ya no hace
        // falta: el bucle solo sale con el buffer lleno, o tirando.
        while (h.hasRemaining()) {
            if (ch.read(h, h.position()) <= 0)
                throw new IOException("STFS: truncated package header (short read, file truncated?)");
        }
        h.flip();
        String magic = new String(h.array(), 0, 4, java.nio.charset.StandardCharsets.ISO_8859_1);
        if (!magic.equals("CON ") && !magic.equals("LIVE") && !magic.equals("PIRS")) return null;
        return h;
    }

    public static int volumeType(ByteBuffer hdr) { return hdr.getInt(0x3A9); }

    /** Title ID from the package metadata (0x360, big-endian). */
    public static String titleId(ByteBuffer hdr) {
        return String.format("%08X", hdr.getInt(0x360));
    }

    /** Content ID from the package metadata (0x32C, 20 bytes, uppercase hex). */
    public static String contentId(ByteBuffer hdr) {
        StringBuilder sb = new StringBuilder(40);
        for (int i = 0; i < 20; i++) sb.append(String.format("%02X", hdr.get(0x32C + i) & 0xFF));
        return sb.toString();
    }

    /** Content type from the package metadata (0x344). Verified against
     *  the real packages: game XBLA 0x000D0000, DLC 0x00000002,
     *  nxeart 0x00030000. A title update carries default.xex too, so
     *  Title ID + xex alone are not enough to call a package the game. */
    public static int contentType(ByteBuffer hdr) { return hdr.getInt(0x344); }
    public static final int CONTENT_DLC = 0x00000002;
    public static final int CONTENT_XBLA = 0x000D0000;
    public static final int CONTENT_GOD = 0x00007000;

    /** Magic (CON /LIVE/PIRS) as text, for diagnostics. */
    public static String magic(ByteBuffer hdr) {
        return new String(hdr.array(), 0, 4, java.nio.charset.StandardCharsets.ISO_8859_1).trim();
    }

    /**
     * True when this STFS package's file table contains a default.xex.
     * This is what separates the game package from nxeart and from DLC
     * packages (both valid LIVE packages with the same Title ID and no
     * default.xex): a folder scan must never accept those as the game.
     */
    public static boolean hasDefaultXex(FileChannel ch, ByteBuffer hdr) {
        if (volumeType(hdr) != VOLUME_STFS) return false;
        try {
            Stfs stfs = new Stfs(ch, hdr);
            java.util.List<Stfs.Entry> entries = stfs.fileTable();
            for (int i = 0; i < entries.size(); i++) {
                IsoExtractor.checkCancelled();
                if (entries.get(i).directory) continue;
                String rel = Stfs.relPath(entries, i);
                int slash = rel.lastIndexOf('/');
                String base = slash >= 0 ? rel.substring(slash + 1) : rel;
                if (base.equalsIgnoreCase("default.xex")) return true;
            }
        } catch (ImportCancelled e) {
            throw e;
        } catch (Exception e) {
            return false;
        }
        return false;
    }

    private static int u24le(ByteBuffer b, int off) {
        return (b.get(off) & 0xFF) | ((b.get(off + 1) & 0xFF) << 8) | ((b.get(off + 2) & 0xFF) << 16);
    }

    // ------------------------------------------------------------------ STFS

    public static final class Stfs {
        public static final class Entry {
            public String name; public boolean contiguous, directory; public int parent, start; public long length;
        }

        private final FileChannel ch;
        private final int headerSize, bpht;
        private final boolean readOnly, rootActive;
        private final int ftBlockCount, ftBlockNumber;
        private final long baseOff;
        private final byte[] topHash = new byte[20];
        private final long capacity;
        private final BitSet verifiedBlocks = new BitSet();
        private int hashMismatches;
        private final java.util.Set<Long> verifiedTables = new java.util.HashSet<>();
        private MessageDigest sha1;
        public int hashMismatches() { return hashMismatches; }
        private final long[] blockStep = new long[2];
        // (Caza ronda 7, A4-R7-06.) Bounded LRU: the old unbounded HashMap
        // kept one 4 KiB hash block per distinct hash-block offset visited
        // until the Stfs was released at the end of the import -- ~43 MB
        // on a very fragmented 7 GiB package (~10.8 K level-0 hash blocks:
        // one hash block covers L[0] = 170 data blocks). 512 entries is
        // 2 MiB worst case and still far above the live working set: a
        // hash block is hit ~170 times in a row while its data blocks are
        // walked, then abandoned, so only a handful of entries are hot at
        // any moment and sequential imports never notice the eviction.
        // Access-ordered so the eviction drops the least-recently-used
        // entry, not an arbitrary one.
        private static final int HASH_CACHE_MAX_ENTRIES = 512;
        private final Map<Long, ByteBuffer> hashCache = new LinkedHashMap<Long, ByteBuffer>(64, 0.75f, true) {
            @Override
            protected boolean removeEldestEntry(Map.Entry<Long, ByteBuffer> eldest) {
                return size() > HASH_CACHE_MAX_ENTRIES;
            }
        };

        public Stfs(FileChannel ch, ByteBuffer d) {
            this.ch = ch;
            headerSize = d.getInt(0x340);
            int vd = 0x379;
            if ((d.get(vd) & 0xFF) != 0x24) {
                for (int off = 0x360; off < 0x390; off++) {
                    if ((d.get(off) & 0xFF) == 0x24 && (d.get(off + 1) & 0xFF) <= 1) { vd = off; break; }
                }
            }
            int flags = d.get(vd + 2) & 0xFF;
            readOnly = (flags & 1) != 0;
            // R9: stfs_xbox.h flags bit1 = root_active_index (secondary
            // backing block for the highest-level hash table).
            rootActive = (flags & 2) != 0;
            ftBlockCount = ((d.get(vd + 3) & 0xFF) | ((d.get(vd + 4) & 0xFF) << 8));
            ftBlockNumber = u24le(d, vd + 5);
            bpht = readOnly ? 1 : 2;
            for (int i = 0; i < 20 && vd + 8 + i < d.limit(); i++) topHash[i] = d.get(vd + 8 + i);
            // R9: vd+0x1C is total_block_count (stfs_xbox.h); vd+0x20 is
            // free blocks INSIDE that total. Summing overcounted writable
            // packages and broke level thresholds.
            capacity = d.limit() > vd + 0x23 ? d.getInt(vd + 0x1C) & 0xFFFFFFFFL : 0;
            // R21: capacity==0 rejected in verifyBlock (ctor cannot throw).
            // R9: corrupt headerSize must not become a negative offset.
            baseOff = (headerSize >= 0x400 && headerSize <= 0x10000000)
                    ? ((headerSize + BLOCK - 1) & ~(BLOCK - 1)) : -1;
            blockStep[0] = L[0] + bpht;
            blockStep[1] = L[1] + (L[0] + 1L) * bpht;
        }

        private long blockToOffset(long bi) {
            long base = L[0], block = bi;
            for (int i = 0; i < 3; i++) {
                block += ((bi + base) / base) * bpht;
                if (bi < base) break;
                base *= L[0];
            }
            return baseOff + (block << 12);
        }

        private long hashBlockNumber(long bi) {
            if (bi < L[0]) return 0;
            long block = (bi / L[0]) * blockStep[0];
            block += ((bi / L[1]) + 1) * bpht;
            return bi < L[1] ? block : block + bpht;
        }

        private ByteBuffer readAt(long off, int n) throws IOException {
            if (off < 0) throw new IOException("STFS: invalid header size " + headerSize);
            ByteBuffer b = ByteBuffer.allocate(n).order(ByteOrder.BIG_ENDIAN);
            while (b.hasRemaining()) { if (ch.read(b, off + b.position()) <= 0) break; }
            b.flip();
            return b;
        }

        private long hashBlockNumberLevel(long bi, int level) {
            if (level == 0) return hashBlockNumber(bi);
            if (level == 1) {
                if (bi < L[1]) return blockStep[0];
                return (bi / L[1]) * blockStep[1] + bpht;
            }
            return blockStep[1];
        }

        private ByteBuffer hashTableAt(long hoff) throws IOException {
            ByteBuffer hb = hashCache.get(hoff);
            if (hb == null) { hb = readAt(hoff, BLOCK); hashCache.put(hoff, hb); }
            return hb;
        }

        /** R9: mirror native GetBlockHash active-table selection. Writable
         *  packages keep two copies of each hash table; root_active_index
         *  picks the copy of the highest level and each upper entry's
         *  levelN_active_index (info_raw bit 0x40000000, stfs_xbox.h)
         *  picks the copy below it. Reading copy 0 always followed the
         *  previous revision's chain on edited CON packages. */
        private void verifyTable(long hoff, ByteBuffer hb, byte[] want, String level)
                throws IOException {
            if (want == null || verifiedTables.contains(hoff)) return;
            boolean zero = true; for (byte x : want) if (x != 0) zero = false;
            if (zero) return;
            if (hb.limit() < BLOCK)
                throw new IOException("STFS: truncated " + level + " hash table");
            try {
                if (sha1 == null) sha1 = MessageDigest.getInstance("SHA-1");
            } catch (Exception e) { return; }
            sha1.reset(); sha1.update(hb.array(), 0, BLOCK);
            if (!java.util.Arrays.equals(sha1.digest(), want)) {
                hashMismatches++;
                throw new IOException("STFS: tabla " + level
                        + " no coincide con su ancla SHA-1; vuelve a copiar el paquete");
            }
            verifiedTables.add(hoff);
        }
        private static byte[] entryHash(ByteBuffer hb, int rec) {
            byte[] h = new byte[20];
            for (int i = 0; i < 20; i++) h[i] = hb.get(rec - 0x14 + i);
            return h;
        }
        private ByteBuffer hashTableFor(long bi) throws IOException {
            long secondary = (!readOnly && rootActive) ? BLOCK : 0;
            byte[] wantL1 = null, wantL0 = null;
            if (capacity > L[1]) {
                long l2off = baseOff + (hashBlockNumberLevel(bi, 2) << 12) + secondary;
                ByteBuffer l2 = hashTableAt(l2off);
                verifyTable(l2off, l2, topHash, "L2");
                int rec2 = (int) (((bi / L[1]) % L[0]) * 0x18 + 0x14);
                if (rec2 + 4 > l2.limit())
                    throw new IOException("STFS: truncated L2 hash table at block " + bi);
                wantL1 = entryHash(l2, rec2);
                if (!readOnly) secondary = (l2.getInt(rec2) & 0x40000000) != 0 ? BLOCK : 0;
            }
            if (capacity > L[0]) {
                long l1off = baseOff + (hashBlockNumberLevel(bi, 1) << 12) + secondary;
                ByteBuffer l1 = hashTableAt(l1off);
                verifyTable(l1off, l1, capacity > L[1] ? wantL1 : topHash, "L1");
                int rec1 = (int) (((bi / L[0]) % L[0]) * 0x18 + 0x14);
                if (rec1 + 4 > l1.limit())
                    throw new IOException("STFS: truncated L1 hash table at block " + bi);
                wantL0 = entryHash(l1, rec1);
                if (!readOnly) secondary = (l1.getInt(rec1) & 0x40000000) != 0 ? BLOCK : 0;
            }
            long hoff = baseOff + (hashBlockNumber(bi) << 12) + secondary;
            ByteBuffer hb = hashTableAt(hoff);
            verifyTable(hoff, hb, capacity > L[0] ? wantL0 : topHash, "L0");
            int rec = (int) ((bi % L[0]) * 0x18);
            if (rec + 0x18 > hb.limit())
                throw new IOException("STFS: truncated hash table at block " + bi + " (package truncated?)");
            return hb;
        }
        private int nextBlock(long bi) throws IOException {
            ByteBuffer hb = hashTableFor(bi);
            int rec = (int) ((bi % L[0]) * 0x18 + 0x14);
            return hb.getInt(rec) & 0xFFFFFF;
        }
        /** R8 deep integrity: SHA-1 of the full 0x1000 block vs its L0
         *  entry, in flight. Hard fail on read-only LIVE/PIRS (validated
         *  0 mismatches on all 9 real packages); count-only on writable
         *  CON until active-table selection has a fixture. Detects
         *  corruption, does not authenticate (no RSA check). */
        private void verifyBlock(long bi, ByteBuffer full, String rel) throws IOException {
            if (bi < 0 || capacity == 0 || bi >= capacity)
                throw new IOException("STFS: block " + bi + " outside package in " + rel);
            if (bi < Integer.MAX_VALUE && verifiedBlocks.get((int) bi)) return;
            ByteBuffer hb = hashTableFor(bi);
            int rec = (int) ((bi % L[0]) * 0x18);
            int status = hb.get(rec + 0x14) & 0xFF;
            try {
                if (sha1 == null) sha1 = MessageDigest.getInstance("SHA-1");
            } catch (Exception e) { return; }
            sha1.reset();
            sha1.update(full.array(), 0, BLOCK);
            byte[] got = sha1.digest();
            // Allocation state is the top 2 bits (2=in use); bit 0x40 is
            // levelN_active_index on upper entries and must not fail L0.
            boolean ok = (status & 0xC0) == 0x80;
            for (int i = 0; i < 20 && ok; i++) if (got[i] != hb.get(rec + i)) ok = false;
            if (!ok) {
                hashMismatches++;
                // R9: active-table selection + synthetic CON fixture
                // verified, so SHA-1 is imposed on writable too.
                throw new IOException("STFS: bloque dañado en " + rel
                        + " (bloque " + bi + "): la copia está corrupta o incompleta; vuelve a copiar el paquete");
            }
            if (bi < Integer.MAX_VALUE) verifiedBlocks.set((int) bi);
        }
        /** Preflight rank: 2 complete manifest, 1 unknown, 0 known incomplete. */
        public int preflightRank() {
            try {
                java.util.Map<String, Long> sizes = new HashMap<>();
                for (Entry e : fileTable()) if (!e.directory) {
                    String base = e.name;
                    Long old = sizes.get(base);
                    if (old == null || e.length > old) sizes.put(base, e.length);
                }
                return GameFiles.manifestOk(sizes) ? 2 : 0;
            } catch (ImportCancelled e) { throw e; }
            catch (Exception e) { return 1; }
        }

        private boolean verifyFileTable;
        public List<Entry> fileTable() throws IOException {
            if (ftBlockCount > 4096) throw new IOException("STFS file table too large");
            List<Entry> out = new ArrayList<>();
            long bi = ftBlockNumber;
            for (int t = 0; t < ftBlockCount; t++) {
                IsoExtractor.checkCancelled(); SetupActivity.touchOp(); // R42 heartbeat
                if (bi == END) throw new IOException("STFS file table chain ended early"); // R42 exact chain
                ByteBuffer blk = readAt(blockToOffset(bi), BLOCK);
                if (verifyFileTable && blk.limit() == BLOCK) verifyBlock(bi, blk, "file table");
                for (int m = 0; m < BLOCK / 0x40; m++) {
                    int o = m * 0x40;
                    // (Ronda 6, auditor F — R6-F4.) Un bloque de tabla corto
                    // (STFS truncado: readAt devuelve menos de BLOCK) hacia
                    // que blk.get(o + 0x28...) tirase IndexOutOfBoundsException,
                    // no IOException: el import moria con err_generic en vez
                    // de un error legible.
                    if (o + 0x40 > blk.limit()) throw new IOException("STFS file table truncated");
                    if (blk.get(o) == 0) break;
                    int flags = blk.get(o + 0x28) & 0xFF;
                    int nlen = flags & 0x3F;
                    Entry e = new Entry();
                    e.name = new String(blk.array(), o, Math.min(nlen, 0x28), java.nio.charset.StandardCharsets.ISO_8859_1);
                    e.contiguous = (flags & 0x40) != 0;
                    e.directory = (flags & 0x80) != 0;
                    e.parent = blk.getShort(o + 0x32) & 0xFFFF;
                    e.start = u24le(blk, o + 0x2F);
                    e.length = blk.getInt(o + 0x34) & 0xFFFFFFFFL;
                    out.add(e);
                    if (out.size() > 65536) throw new IOException("STFS too many entries");
                }
                bi = nextBlock(bi);
            }
            // R42: declared count must end exactly at END; a longer
            // chain means entries the table count disowns.
            if (ftBlockCount > 0 && bi != END)
                throw new IOException("STFS file table chain longer than declared");
            // R42: parent must be root or an earlier entry (native
            // parity); future/self/cyclic parents truncated paths.
            for (int i = 0; i < out.size(); i++) {
                int parent = out.get(i).parent;
                if (parent != 0xFFFF && (parent >= i || !out.get(parent).directory))
                    throw new IOException("STFS entry parent out of order");
            }
            return out;
        }

        public static String relPath(List<Entry> entries, int idx) {
            List<String> parts = new ArrayList<>();
            HashSet<Integer> seen = new HashSet<>();
            int i = idx;
            while (i != 0xFFFF) {
                if (i < 0 || i >= entries.size() || !seen.add(i))
                    throw new IllegalStateException("STFS entry parent invalid"); // R42
                if (seen.size() > 64) throw new IllegalStateException("STFS path too deep");
                IsoExtractor.checkCancelled();
                String comp = entries.get(i).name.replace('\\', '/');
                StringBuilder sb = new StringBuilder();
                for (String c : comp.split("/")) {
                    if (c.isEmpty() || c.equals(".") || c.equals("..")) continue;
                    if (sb.length() > 0) sb.append('/');
                    sb.append(c);
                }
                if (sb.length() > 0) parts.add(sb.toString());
                i = entries.get(i).parent;
            }
            Collections.reverse(parts);
            return String.join("/", parts);
        }

        /** Extract one named entry (dashboard art); capped, .part+rename. */
        public boolean extractEntry(String want, File out, long cap) throws IOException {
            java.util.List<Entry> table = fileTable();
            // Prefer a root entry; skip invalid candidates instead of
            // giving up on the first one.
            table.sort((a, b) -> Boolean.compare(a.parent != 0xFFFF, b.parent != 0xFFFF));
            for (Entry e : table) {
                if (e.directory || !e.name.equalsIgnoreCase(want)) continue;
                if (e.length <= 0 || e.length > cap) continue;
                File parent = out.getParentFile();
                if (parent != null && !parent.isDirectory() && !parent.mkdirs()) return false;
                File tmp = new File(parent, out.getName() + ".part");
                try (java.io.FileOutputStream fos = new FileOutputStream(tmp);
                     OutputStream os = fos) {
                    long bi = e.start, remaining = e.length;
                    java.util.BitSet seenBlocks = new java.util.BitSet();
                    while (remaining > 0 && bi != END) {
                        if (bi < 0 || bi >= Integer.MAX_VALUE || seenBlocks.get((int) bi)) throw new IOException("STFS: cadena de bloques cíclica");
                        seenBlocks.set((int) bi);
                        IsoExtractor.checkCancelled(); SetupActivity.touchOp(); // R42
                        int n = (int) Math.min(BLOCK, remaining);
                        ByteBuffer b = readAt(blockToOffset(bi), BLOCK);
                        if (b.limit() < BLOCK) throw new IOException("STFS art short read");
                        verifyBlock(bi, b, want);
                        os.write(b.array(), 0, n);
                        remaining -= n;
                        bi = e.contiguous ? bi + 1 : nextBlock(bi);
                    }
                    if (remaining > 0) throw new IOException("STFS art truncated");
                    os.flush(); fos.getFD().sync();
                } catch (ImportCancelled ex) { tmp.delete(); throw ex; }
                catch (IOException | RuntimeException ex) {
                    tmp.delete(); continue; // R22 try next candidate
                }
                if (tmp.length() != e.length) { tmp.delete(); continue; }
                File prev = new File(parent, out.getName() + ".prev");
                if (out.exists()) { prev.delete(); if (!out.renameTo(prev)) { tmp.delete(); continue; } }
                if (tmp.renameTo(out)) { prev.delete(); return true; }
                if (prev.exists()) prev.renameTo(out);
                tmp.delete();
            }
            return false;
        }

        /** Extract every file into dest; returns default.xex if there was one. */
        public File extractAll(File dest, IsoExtractor.Progress progress) throws IOException {
            verifyFileTable = true;
            List<Entry> entries = fileTable();
            long total = 0, done = 0;
            for (Entry e : entries) if (!e.directory) {
                total = Math.addExact(total, e.length);
                if (total > (16L << 30)) throw new IOException("STFS: total extraído supera 16 GiB");
            }
            File xex = null;
            java.util.Set<String> seenPaths = new java.util.HashSet<>();
            for (int i = 0; i < entries.size(); i++) {
                IsoExtractor.checkCancelled();
                Entry e = entries.get(i);
                String rel = relPath(entries, i);
                if (rel.isEmpty()) {
                    if (!e.directory) throw new IOException("STFS file entry with empty name"); // R42
                    continue;
                }
                if (new File(rel).getName().startsWith(".import-")) continue;
                File out = new File(dest, rel);
                // (Caza ronda 6, A4-R6-06.) startsWith sin separador dejaba
                // pasar un hermano con prefijo (game-evil pasa como game):
                // exigir el separador tras el destino.
                if (!out.getCanonicalPath().startsWith(dest.getCanonicalPath() + File.separator)) throw new IOException("ruta fuera de destino: " + out.getName());
                if (e.directory) {
                    if (!seenPaths.add(rel.toLowerCase(java.util.Locale.US)))
                        throw new IOException("STFS: duplicate path in package: " + rel);
                    out.mkdirs(); continue;
                }
                // A second entry with the same output path (or a
                // case-variant colliding on the external FS) must never
                // silently truncate the first: the last default.xex used
                // to win, even a 0-byte placeholder.
                if (!seenPaths.add(rel.toLowerCase(java.util.Locale.US))
                        || !seenPaths.add((rel + ".part").toLowerCase(java.util.Locale.US)))
                    throw new IOException("STFS: duplicate file in package: " + rel);
                if ((out.getName().equalsIgnoreCase("default.xex") || out.getName().toLowerCase(java.util.Locale.US).endsWith(".ipk")) && e.length <= 0)
                    throw new IOException("STFS: default.xex declares 0 bytes in the package table");
                File parent = out.getParentFile();
                if (parent != null && !parent.isDirectory() && !parent.mkdirs()) throw new IOException("mkdir " + parent);
                {
                    // Always extract: skip-by-size accepted stale bytes
                    // from a previous failed import without any hash.
                    // Write to a sibling tmp and rename, so a failure
                    // never leaves a truncated file at the real path.
                    File tmpOut = new File(parent, out.getName() + ".part");
                    try (FileOutputStream os = new FileOutputStream(tmpOut)) {
                        long bi = e.start, remaining = e.length;
                        int blocks = 0;
                        java.util.BitSet seenBlocks = new java.util.BitSet();
                        while (remaining > 0 && bi != END) {
                            if (bi < 0 || bi >= Integer.MAX_VALUE || seenBlocks.get((int) bi)) throw new IOException("STFS: cadena de bloques cíclica en " + rel);
                            seenBlocks.set((int) bi);
                            if ((++blocks & 255) == 0) {
                                IsoExtractor.checkCancelled();
                                if (progress != null) progress.onProgress(rel, done, total);
                            }
                            int n = (int) Math.min(BLOCK, remaining);
                            ByteBuffer b = readAt(blockToOffset(bi), BLOCK);
                            // (Caza ronda 6, A4-R6-03.) La lectura corta y
                            // la cadena de bloques rota terminaban el bucle
                            // en silencio y dejaban un archivo corto que
                            // pasaba la validacion de titulo (solo mira
                            // 16 KiB de cabecera). El ISO y GoD SI tiran
                            // en lectura corta (R7-F3 / R8-F3): misma
                            // convencion aqui, antes de escribir nada.
                            if (b.limit() < BLOCK) throw new IOException("STFS: short read at block " + bi + " (truncated package?)");
                            verifyBlock(bi, b, rel);
                            os.write(b.array(), 0, n);
                            done += n;
                            remaining -= n;
                            bi = e.contiguous ? bi + 1 : nextBlock(bi);
                        }
                        os.flush(); os.getFD().sync();
                        if (remaining > 0) throw new IOException("STFS: truncated file " + rel + ": block chain ended at " + (e.length - remaining) + " of " + e.length + " bytes");
                    }
                    // (Caza ronda 6, A4-R6-03.) Comprobacion final: el
                    // archivo en disco debe medir exactamente lo que la
                    // tabla promete, aunque el bucle de arriba no fallara.
                    if (tmpOut.length() != e.length) throw new IOException("STFS: truncated file " + rel + ": wrote " + tmpOut.length() + " of " + e.length + " bytes");
                    if (out.exists() && !out.delete()) throw new IOException("STFS: cannot replace " + rel);
                    if (!tmpOut.renameTo(out)) throw new IOException("STFS: cannot install " + rel);
                    if (progress != null) progress.onProgress(rel, done, total);
                }
                if (out.getName().equalsIgnoreCase("default.xex") && (xex == null || depthOf(out) < depthOf(xex))) xex = out;
            }
            return xex;
        }
    }

    // ------------------------------------------------------------------ SVOD

    /**
     * GDFX sector source over a Games-on-Demand container. {@code hdr} is the
     * 0x400-byte package header, {@code files} the data fragments in order
     * (just the header file for the single-file layout).
     */
    public static final class Svod implements IsoExtractor.SectorSource {
        private static final long BPF = 0x14388, MAXF = 0xA290000L;
        private final List<FileChannel> files;
        private final List<ParcelFileDescriptor> pfds;
        private final boolean egdf;
        private final long startDataBlock;
        private final String layout;
        private final ByteBuffer vd;
        private final byte[] rootHash = new byte[20];
        private final java.util.Map<Integer, Boolean> fragVerified = new java.util.HashMap<>();
        private final BitSet verifiedBlocks = new BitSet();
        private final BitSet verifiedSubs = new BitSet();

        public Svod(ByteBuffer hdr, List<ParcelFileDescriptor> pfds) throws IOException {
            this(hdr, dupChannels(pfds), pfds);
        }
        // R21 note: dupChannels closes partials; constructor failure after
        // dup is closed by openSvod caller via closeChannelsOnFailure below.
        private static List<FileChannel> dupChannels(List<ParcelFileDescriptor> pfds) throws IOException {
            List<FileChannel> out = new ArrayList<>();
            try {
                // R25: keep dup PFDs in pfds list: constructor failure
                // caller closes them; Svod.close closes them after channels.
                for (ParcelFileDescriptor p : new ArrayList<>(pfds)) {
                    ParcelFileDescriptor d = p.dup(); pfds.add(d);
                    out.add(new FileInputStream(d.getFileDescriptor()).getChannel());
                }
            } catch (IOException | RuntimeException e) {
                for (FileChannel c : out) try { c.close(); } catch (Exception ignored) { }
                throw e;
            }
            return out;
        }
        // Package-private for the synthetic EGDF fixture harness.
        Svod(ByteBuffer hdr, List<FileChannel> channels, List<ParcelFileDescriptor> pfds) throws IOException {
            this.pfds = pfds == null ? new ArrayList<>() : pfds;
            files = channels;
            // Absolute gets: Buffer.position() returns Buffer (not
            // ByteBuffer) at source level 8, so chaining .get(byte[])
            // after it does not compile (run #76).
            for (int i = 0; i < rootHash.length; i++)
                rootHash[i] = hdr.get(0x37D + i);
            int v = 0x379;
            egdf = (hdr.get(v + 0x18) & 0x40) != 0;
            startDataBlock = u24le(hdr, v + 0x1C);
            int dataFileCount = hdr.getInt(0x39D);
            if (dataFileCount < 1 || dataFileCount > 1024 || files.isEmpty())
                throw new IOException("GoD: cabecera corrupta (data files=" + dataFileCount + ")");
            FileChannel f0 = files.get(0);
            long magicOff;
            // R10: layout by magic, flag only orders the probe.
            long[] offs = egdf ? new long[]{0x2000, 0x12000, 0xD000}
                    : new long[]{0x12000, 0xD000, 0x2000};
            String found = null; magicOff = -1;
            for (long off : offs) if (magicAt(f0, off)) {
                magicOff = off;
                found = off == 0x2000 ? "egdf" : off == 0x12000 ? "xsf" : "single";
                break;
            }
            if (found == null) throw new IOException("GoD: GDFX magic block not found");
            if (found.equals("single") && dataFileCount > 1)
                throw new IOException("GoD: single-file layout but header declares " + dataFileCount + " data files");
            layout = found;
            long wantStart = layout.equals("egdf") ? 17 : layout.equals("xsf") ? 0 : 16;
            if (startDataBlock != wantStart)
                throw new IOException("GoD: cabecera incoherente (layout " + layout + ", start=" + startDataBlock + ")");
            for (int i = 0; i < files.size(); i++) {
                long sz = files.get(i).size();
                if (i < files.size() - 1 && sz != MAXF)
                    throw new IOException("GoD: fragmento " + i + " incompleto (" + sz + " bytes)");
                if (i == files.size() - 1 && files.size() > 1 && sz > MAXF)
                    throw new IOException("GoD: último fragmento demasiado grande (" + sz + ")");
                if (layout.equals("single") && sz > 0xB000 + MAXF)
                    throw new IOException("GoD: layout single no soportado (tamaño " + sz + ")");
            }
            vd = ByteBuffer.allocate(0x800).order(ByteOrder.LITTLE_ENDIAN);
            while (vd.hasRemaining()) { if (f0.read(vd, magicOff + vd.position()) <= 0) break; }
            vd.flip();
            // (Hunt v1.4.6 ronda 4, A4-R4-12.) Same truncated-descriptor
            // hole as IsoExtractor.list(): a GoD cut short after the 20
            // magic bytes left vd short, and the getInt(0x14/0x18) calls
            // in list() threw BufferUnderflowException (unchecked). Fail
            // here, at open time, with a clean IOException instead.
            if (vd.limit() < 0x1C) throw new IOException("GoD: truncated volume descriptor");
        }

        private static boolean magicAt(FileChannel f, long off) throws IOException {
            if (off + 20 > f.size()) return false;
            ByteBuffer m = ByteBuffer.allocate(20);
            // (Caza ronda 7, A4-R7-05.) Same family as A4-R6-09: the old
            // code ignored f.read()'s return, so a short read (a SAF
            // provider handing back fewer bytes than f.size() promises)
            // degraded to "no magic at this offset" and the Svod
            // constructor ended up throwing "GDFX magic block not
            // found" -- the wrong diagnosis for a truncated container.
            // Loop until the 20 bytes are in, like readAt()/readHeader()
            // do elsewhere in this file; a short read is a truncated
            // file, so say so (distinct message from the constructor's
            // "not found"). The size guard above still returns false
            // when the offset is out of range by the file's own size.
            while (m.hasRemaining()) {
                if (f.read(m, off + m.position()) <= 0)
                    throw new IOException("GoD: truncated GDFX magic block at offset 0x"
                            + Long.toHexString(off) + " (short read, file truncated?)");
            }
            m.flip();
            return IsoExtractor.isGdfxMagic(m);
        }

        /** -> {fragment index, byte offset in that fragment} */
        private long[] blockToOffset(long block) {
            long tb = block - startDataBlock * 2 + (layout.equals("egdf") ? 2 : 0);
            long fb = tb % BPF, fi = tb / BPF;
            long l0 = fb / 0x198 + 1;
            long offset = l0 * 0x1000 + (l0 / 0xA1C4 + 1) * 0x1000;
            if (layout.equals("single")) offset += 0xB000;
            long addr = fb * 0x800 + offset;
            if (addr >= MAXF) { fi += 1; addr = addr % MAXF + 0x2000; }
            return new long[]{fi, addr};
        }

        private byte[] readPhys(int fi, long off, int len) throws IOException {
            FileChannel f = files.get(fi);
            if (off + len > f.size()) return null;
            ByteBuffer b = ByteBuffer.allocate(len);
            while (b.hasRemaining()) if (f.read(b, off + b.position()) <= 0) return null;
            return b.array();
        }
        private static byte[] sha1(byte[] d) {
            try { return java.security.MessageDigest.getInstance("SHA-1").digest(d); }
            catch (Exception e) { return new byte[20]; }
        }
        private long baseOff() { return layout.equals("single") ? 0xB000 : 0; }
        private boolean fragVerified(int fi) throws IOException {
            // R22 iterative chain (no recursion depth = fragments)
            for (int k = 0; k < fi; k++) if (!fragVerified.containsKey(k)) fragVerifiedOne(k);
            return fragVerifiedOne(fi);
        }
        private boolean fragVerifiedOne(int fi) throws IOException {
            Boolean cached = fragVerified.get(fi);
            if (cached != null) return cached;
            boolean ok = false;
            byte[] master = readPhys(fi, baseOff(), 0x1000);
            if (master != null) {
                byte[] anchor = null;
                if (fi == 0) anchor = rootHash;
                else if (Boolean.TRUE.equals(fragVerified.get(fi - 1))) {
                    byte[] prev = readPhys(fi - 1, baseOff(), 0x1000);
                    if (prev != null) {
                        anchor = java.util.Arrays.copyOfRange(prev, 203 * 20, 204 * 20);
                        boolean zero = true; for (byte x : anchor) if (x != 0) zero = false;
                        if (zero) anchor = null;
                    }
                }
                if (anchor != null) {
                    boolean zero = true; for (byte x : anchor) if (x != 0) zero = false;
                    ok = zero || java.util.Arrays.equals(sha1(master), anchor);
                    if (!ok) throw new IOException("GoD: fragmento " + fi
                            + " no coincide con su ancla SHA-1; vuelve a copiar tu juego");
                }
            }
            fragVerified.put(fi, ok);
            return ok;
        }
        /** R10 anchored SHA-1: only when chain anchors to header. */
        private void verifySector(long sector) throws IOException {
            long tb = sector - startDataBlock * 2 + (layout.equals("egdf") ? 2 : 0);
            if (tb < 0) return;
            long fb = tb % BPF; int fi = (int) (tb / BPF);
            if (fi < 0 || fi >= files.size() || !fragVerified(fi)) return;
            long db = fb / 2;
            int key = fi * 41472 + (int) db;
            if (verifiedBlocks.get(key)) return;
            long sub = db / 204, entry = db % 204;
            int subKey = fi * 204 + (int) sub;
            byte[] master = readPhys(fi, baseOff(), 0x1000);
            if (master == null) throw new IOException("GoD: fragmento truncado " + fi);
            if (!verifiedSubs.get(subKey)) {
                byte[] subBytes = readPhys(fi, baseOff() + 0x1000 + sub * 0xCD000L, 0x1000);
                if (subBytes == null) throw new IOException("GoD: tabla truncada en fragmento " + fi);
                byte[] want = java.util.Arrays.copyOfRange(master, (int) sub * 20, (int) sub * 20 + 20);
                if (!java.util.Arrays.equals(sha1(subBytes), want))
                    throw new IOException("GoD: bloque dañado en fragmento " + fi + " (hash de tabla); vuelve a copiar tu juego");
                verifiedSubs.set(subKey);
            }
            byte[] subBytes = readPhys(fi, baseOff() + 0x1000 + sub * 0xCD000L, 0x1000);
            byte[] block = readPhys(fi, baseOff() + 0x2000 + sub * 0xCD000L + entry * 0x1000L, 0x1000);
            if (subBytes == null || block == null)
                throw new IOException("GoD: bloque truncado en fragmento " + fi);
            byte[] want = java.util.Arrays.copyOfRange(subBytes, (int) entry * 20, (int) entry * 20 + 20);
            if (!java.util.Arrays.equals(sha1(block), want))
                throw new IOException("GoD: bloque dañado en fragmento " + fi + "; vuelve a copiar tu juego");
            verifiedBlocks.set(key);
        }

        @Override public ByteBuffer volumeDescriptor() { return vd.duplicate().order(ByteOrder.LITTLE_ENDIAN); }

        @Override public void read(long sector, ByteBuffer dst) throws IOException {
            int count = (dst.remaining() + 0x7FF) / 0x800;
            int i = 0;
            while (i < count && dst.hasRemaining()) {
                if ((i & 31) == 0) IsoExtractor.checkCancelled(); // R11
                verifySector(sector + i);
                long[] fa = blockToOffset(sector + i);
                int run = 1;
                while (i + run < count) {
                    long[] nx = blockToOffset(sector + i + run);
                    if (nx[0] != fa[0] || nx[1] != fa[1] + run * 0x800L) break;
                    run++;
                }
                // (Ronda 8, auditor F - R8-F3.) blockToOffset() puede
                // devolver fragmento u offset NEGATIVOS cuando el sector
                // pedido cae por debajo del primer bloque de datos (vd
                // corrupto/truncado con un rootSector basura: tb < 0; en
                // Java % y / truncan hacia cero, asi que tb negativo da
                // fi <= 0 y addr negativo, mientras extract.py usa //
                // y % con signo de divisor). El guard solo miraba
                // fa[0] >= size, asi que un fi negativo llegaba a
                // files.get(-n) (IndexOutOfBoundsException) o un addr
                // negativo a FileChannel.read (IllegalArgumentException):
                // excepciones no chequeadas que el import solo reporta
                // como err_generic (misma familia que R6-F4). Un sector
                // valido nunca mapea negativo.
                for (int v = 1; v < run; v++) verifySector(sector + i + v); // R22 all sectors
                if (fa[0] < 0 || fa[0] >= files.size() || fa[1] < 0) throw new IOException("GoD: block maps outside the container (sector " + (sector + i) + ", truncated/corrupt?)");
                FileChannel f = files.get((int) fa[0]);
                int want = (int) Math.min(run * 0x800L, dst.remaining());
                ByteBuffer slice = dst.duplicate();
                slice.limit(dst.position() + want);
                long off = fa[1];
                while (slice.hasRemaining()) {
                    int n = f.read(slice, off);
                    if (n <= 0) throw new IOException("GoD: short read in fragment " + fa[0]);
                    off += n;
                }
                dst.position(dst.position() + want);
                i += run;
            }
        }

        @Override public void close() {
            for (FileChannel f : files) try { f.close(); } catch (IOException ignored) { }
            // Closing a channel opened over a borrowed FileDescriptor does
            // not close the fd on Android: the dups stay owned by their PFD.
            // Detaching them here leaked one fd per fragment; close them all.
            for (ParcelFileDescriptor p : pfds) try { p.close(); } catch (IOException ignored) { }
        }
    }

    // ------------------------------------------------------------- SAF glue

    /** A CON/LIVE/PIRS header found while scanning a picked folder. */
    public static final class Found {
        public final Uri headerDoc; public final String name; public final ByteBuffer hdr; public final Uri dataDirDoc;
        public int depth; public String path = ""; public long size; public int rank = 1;
        public boolean svodNoData;
        Found(Uri h, String n, ByteBuffer b, Uri d) { headerDoc = h; name = n; hdr = b; dataDirDoc = d; }
        public int volumeType() { return StfsExtractor.volumeType(hdr); }
    }
    public static boolean lastScanTruncated;
    /** R8: all game candidates, BFS, deterministic order, ranked
     *  complete > unknown > known-incomplete, depth, path. Cap 50000. */
    public static java.util.List<Found> findAllInTree(ContentResolver cr, Uri tree, String docId, String wantTitleId) {
        lastScanTruncated = false;
        java.util.List<Found> out = new ArrayList<>();
        ArrayDeque<String[]> q = new ArrayDeque<>();
        q.add(new String[]{docId, "0", ""});
        int scanned = 0;
        java.util.HashSet<String> seenDocs = new java.util.HashSet<>();
        while (!q.isEmpty()) {
            IsoExtractor.checkCancelled();
            String[] cur = q.poll();
            int depth = Integer.parseInt(cur[1]);
            if (depth > 12) { lastScanTruncated = true; continue; }
            Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, cur[0]);
            List<String[]> rows = new ArrayList<>();
            try (Cursor c = cr.query(children, new String[]{
                    DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                    DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                    DocumentsContract.Document.COLUMN_MIME_TYPE,
                    DocumentsContract.Document.COLUMN_SIZE}, null, null, null, SetupActivity.opSignal())) {
                while (c != null && c.moveToNext()) {
                    IsoExtractor.checkCancelled(); SetupActivity.touchOp();
                    if (rows.size() > 50000) { lastScanTruncated = true; break; }
                    rows.add(new String[]{c.getString(0), c.getString(1), c.getString(2), c.getString(3)});
                }
            } catch (ImportCancelled e) { throw e; } catch (Exception e) { lastScanTruncated = true; continue; }
            Collections.sort(rows, (a, b) -> {
                String an = a[1] == null ? "" : a[1].toLowerCase(java.util.Locale.US);
                String bn = b[1] == null ? "" : b[1].toLowerCase(java.util.Locale.US);
                int d = an.compareTo(bn);
                return d != 0 ? d : String.valueOf(a[0]).compareTo(String.valueOf(b[0]));
            });
            Map<String, String> dirs = new HashMap<>();
            for (String[] r : rows) if (DocumentsContract.Document.MIME_TYPE_DIR.equals(r[2]) && r[1] != null)
                dirs.put(r[1].toLowerCase(java.util.Locale.US), r[0]);
            for (String[] r : rows) {
                IsoExtractor.checkCancelled();
                if (++scanned > 50000) { lastScanTruncated = true; q.clear(); break; }
                String path = cur[2].isEmpty() ? String.valueOf(r[1]) : cur[2] + "/" + r[1];
                if (DocumentsContract.Document.MIME_TYPE_DIR.equals(r[2])) {
                    if (r[1] != null && r[1].toLowerCase(java.util.Locale.US).endsWith(".data")) continue;
                    q.add(new String[]{r[0], String.valueOf(depth + 1), path});
                    continue;
                }
                long size = 0;
                try { size = r[3] == null ? 0 : Long.parseLong(r[3]); } catch (NumberFormatException ignored) { }
                if (size > 0 && size < 0x3B0) continue;
                // R18: never Binder-open extracted/media files while
                // hunting the package (GB .ipk in cloud providers).
                String ln = r[1] == null ? "" : r[1].toLowerCase(java.util.Locale.US);
                if (ln.endsWith(".ipk") || ln.endsWith(".xex") || ln.endsWith(".mp4")
                        || ln.endsWith(".wmv") || ln.endsWith(".png") || ln.endsWith(".jpg")
                        || ln.endsWith(".jpeg") || ln.endsWith(".txt") || ln.endsWith(".xml"))
                    continue;
                if (r[0] == null || !seenDocs.add(r[0])) continue;
                Uri doc = DocumentsContract.buildDocumentUriUsingTree(tree, r[0]);
                try (ParcelFileDescriptor pfd = cr.openFileDescriptor(doc, "r", SetupActivity.opSignal())) {
                    if (pfd == null) continue;
                    try (FileChannel ch = new FileInputStream(pfd.getFileDescriptor()).getChannel()) {
                        ByteBuffer hdr = readHeader(ch);
                        // R18: pipe fd (size 0) = partial scan, honest
                        // error upstream instead of "game not found".
                        if (hdr == null && ch.size() == 0) lastScanTruncated = true;
                        if (hdr == null || wantTitleId == null
                                || !titleId(hdr).equalsIgnoreCase(wantTitleId)) continue;
                        boolean svod = volumeType(hdr) == VOLUME_SVOD;
                        if (svod && contentType(hdr) != CONTENT_GOD && contentType(hdr) != CONTENT_XBLA) continue;
                        if (!svod && (volumeType(hdr) != VOLUME_STFS || contentType(hdr) != CONTENT_XBLA
                                || !hasDefaultXex(ch, hdr))) continue;
                        String dataDirId = dirs.get((r[1] + ".data").toLowerCase(java.util.Locale.US));
                        Uri dataDir = dataDirId == null ? null
                                : DocumentsContract.buildDocumentUriUsingTree(tree, dataDirId);
                        Found f = new Found(doc, r[1], hdr, dataDir);
                        f.depth = depth; f.path = path; f.size = size;
                        if (svod && (hdr.getInt(0x39D) < 1 || (hdr.getInt(0x39D) > 1 && dataDir == null))) {
                            f.svodNoData = true; f.rank = 0;
                        } else if (!svod) {
                            f.rank = new Stfs(ch, hdr).preflightRank();
                        } else f.rank = 1;
                        out.add(f);
                    }
                } catch (ImportCancelled e) { throw e; }
                  catch (Exception e) { lastScanTruncated = true; continue; }
            }
        }
        Collections.sort(out, (a, b) -> {
            if (a.rank != b.rank) return Integer.compare(b.rank, a.rank);
            if (a.depth != b.depth) return Integer.compare(a.depth, b.depth);
            return a.path.compareTo(b.path);
        });
        if (out.size() > 8) { lastScanTruncated = true; out = new ArrayList<>(out.subList(0, 8)); }
        return out;
    }

    /**
     * Walk a picked document tree (depth-bounded) looking for a package header,
     * preferring an SVOD header with its '.data' folder beside it (a GoD dump).
     */
    public static Found findInTree(ContentResolver cr, Uri tree, String docId, int depth) {
        return findInTree(cr, tree, docId, depth, null);
    }

    /**
     * As above, but only accepting packages that can really be the game
     * {@code wantTitleId}: matching Title ID and, for STFS, a default.xex
     * in the file table (nxeart and DLC packages are ignored, never
     * hijack an extracted folder); for SVOD, its '.data' folder beside it.
     */
    public static Found findInTree(ContentResolver cr, Uri tree, String docId, int depth, String wantTitleId) {
        IsoExtractor.checkCancelled();
        if (depth > 12) return null;
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, docId);
        List<String[]> rows = new ArrayList<>();
        try (Cursor c = cr.query(children, new String[]{
                DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                DocumentsContract.Document.COLUMN_MIME_TYPE,
                DocumentsContract.Document.COLUMN_SIZE}, null, null, null, SetupActivity.opSignal())) {
            while (c != null && c.moveToNext()) rows.add(new String[]{c.getString(0), c.getString(1), c.getString(2), c.getString(3)});
        } catch (Exception e) {
            return null;
        }
        Map<String, String> dirs = new HashMap<>();
        for (String[] r : rows) if (DocumentsContract.Document.MIME_TYPE_DIR.equals(r[2]) && r[1] != null) dirs.put(r[1].toLowerCase(java.util.Locale.US), r[0]);
        Found best = null;
        for (String[] r : rows) {
            IsoExtractor.checkCancelled();
            if (DocumentsContract.Document.MIME_TYPE_DIR.equals(r[2])) continue;
            long size = 0;
            try { size = r[3] == null ? 0 : Long.parseLong(r[3]); } catch (NumberFormatException ignored) { }
            if (size > 0 && size < 0x3B0) continue;
            Uri doc = DocumentsContract.buildDocumentUriUsingTree(tree, r[0]);
            ByteBuffer hdr;
            boolean gamePackage;
            try (ParcelFileDescriptor pfd = cr.openFileDescriptor(doc, "r", SetupActivity.opSignal())) {
                if (pfd == null) continue;
                try (FileChannel ch = new FileInputStream(pfd.getFileDescriptor()).getChannel()) {
                    // (Hunt v1.4.6 ronda 8, A4-R8-03.) readHeader tira
                    // IOException en lectura corta (paquete truncado);
                    // aqui se traga a proposito y el archivo se salta,
                    // igual que un no-paquete: esto es un escaneo de
                    // carpeta buscando CUALQUIER paquete valido, y un
                    // candidato truncado no debe abortar la busqueda de
                    // los demas. Si la carpeta solo contiene el
                    // truncado, el import termina en "no se encontro el
                    // juego en la carpeta" -- diagnostico menos preciso
                    // que en importPackage (fichero unico, donde el
                    // throw si llega al usuario), pero abortar el
                    // escaneo seria peor: una carpeta puede tener el
                    // truncado Y el valido. Decision documentada.
                    hdr = readHeader(ch);
                    // Filter while the channel is still open: checking
                    // the file table needs it.
                    gamePackage = hdr != null && (wantTitleId == null
                            || (titleId(hdr).equalsIgnoreCase(wantTitleId)
                                && ((volumeType(hdr) == VOLUME_SVOD
                                        && (contentType(hdr) == CONTENT_GOD || contentType(hdr) == CONTENT_XBLA))
                                    || (volumeType(hdr) == VOLUME_STFS
                                        && contentType(hdr) == CONTENT_XBLA
                                        && hasDefaultXex(ch, hdr)))));
                }
            } catch (ImportCancelled e) {
                throw e;
            } catch (Exception e) {
                continue;
            }
            if (hdr == null || !gamePackage) continue;
            String dataDirId = dirs.get((r[1] + ".data").toLowerCase(java.util.Locale.US));
            Uri dataDir = dataDirId == null ? null : DocumentsContract.buildDocumentUriUsingTree(tree, dataDirId);
            Found f = new Found(doc, r[1], hdr, dataDir);
            if (volumeType(hdr) == VOLUME_SVOD && dataDir != null) return f;
            // A multi-part SVOD header without its '.data' folder cannot
            // be imported; do not let it shadow a usable package.
            if (volumeType(hdr) == VOLUME_SVOD && hdr.getInt(0x39D) > 1 && dataDir == null) continue;
            if (best == null) best = f;
        }
        for (String[] r : rows) {
            if (!DocumentsContract.Document.MIME_TYPE_DIR.equals(r[2]) || (r[1] != null && r[1].toLowerCase(java.util.Locale.US).endsWith(".data"))) continue;
            Found f = findInTree(cr, tree, r[0], depth + 1, wantTitleId);
            if (f != null && (f.volumeType() == VOLUME_SVOD && f.dataDirDoc != null)) return f;
            if (best == null) best = f;
        }
        return best;
    }

    /** Open an SVOD container: header + (optional) .data fragments, sorted by name. */
    public static IsoExtractor openSvod(ContentResolver cr, Found f, Uri tree) throws IOException {
        int dataFileCount = f.hdr.getInt(0x39D);
        List<ParcelFileDescriptor> pfds = new ArrayList<>();
        try {
            if (dataFileCount < 0 || dataFileCount > 1024) throw new IOException("GoD: cabecera corrupta");
            if (dataFileCount <= 1 && f.dataDirDoc == null) {
                // (Ronda 5, auditor F — R5-F2.) openFileDescriptor() puede devolver
                // null; el null entraba en pfds y el constructor Svod tiraba NPE
                // en new FileInputStream(p.getFileDescriptor()).
                ParcelFileDescriptor pfd = cr.openFileDescriptor(f.headerDoc, "r", SetupActivity.opSignal());
                if (pfd == null) throw new IOException("GoD: cannot open " + f.headerDoc);
                pfds.add(pfd);
            } else {
                if (f.dataDirDoc == null) throw new IOException("GoD: '" + f.name + ".data' folder not found next to the header - pick the folder that holds both");
                String dataId = DocumentsContract.getDocumentId(f.dataDirDoc);
                Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, dataId);
                List<String[]> parts = new ArrayList<>();
                try (Cursor c = cr.query(children, new String[]{
                        DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                        DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                        DocumentsContract.Document.COLUMN_MIME_TYPE}, null, null, null, SetupActivity.opSignal())) {
                    while (c != null && c.moveToNext()) {
                        IsoExtractor.checkCancelled(); SetupActivity.touchOp();
                        if (parts.size() > 4096) throw new IOException("GoD: demasiados fragmentos");
                        if (DocumentsContract.Document.MIME_TYPE_DIR.equals(c.getString(2))) continue;
                        // (Ronda 8, auditor F - R8-F4.) Solo los fragmentos
                        // DataNNNN son datos: un archivo extra en .data
                        // (Thumbs.db, desktop.ini, .DS_Store) hacia fallar
                        // el import con "incomplete copy?" aunque todos los
                        // fragmentos estuvieran presentes. Los fragmentos
                        // GoD se llaman siempre Data0000..DataNNNN
                        // (extract.py:682). El sort null-safe de R6-F5 se
                        // mantiene: un nombre null simplemente no casa.
                        String nm = c.getString(1);
                        if (nm != null && nm.matches("(?i)Data\\d+")) parts.add(new String[]{c.getString(0), nm});
                    }
                }
                // (Ronda 6, auditor F — R6-F5.) DISPLAY_NAME puede ser null en
                // algunos providers; el comparador tiraba NPE y el import GoD
                // multipart moria con err_generic.
                Collections.sort(parts, (a, b) -> {
                    if (a[1] == null) return b[1] == null ? 0 : -1;
                    if (b[1] == null) return 1;
                    return a[1].compareToIgnoreCase(b[1]);
                });
                // R42: empty .data placeholder beside a single-file
                // SVOD header must not reject a complete layout.
                if (dataFileCount <= 1 && parts.isEmpty()) {
                    ParcelFileDescriptor pfd = cr.openFileDescriptor(f.headerDoc, "r", SetupActivity.opSignal());
                    if (pfd == null) throw new IOException("GoD: cannot open " + f.headerDoc);
                    pfds.add(pfd);
                    return new IsoExtractor(new Svod(f.hdr, pfds));
                }
                if (parts.size() != dataFileCount)
                    throw new IOException("GoD: header expects " + dataFileCount + " data files, folder holds " + parts.size() + " (incomplete copy?)");
                // (Caza ronda 6, A4-R6-11.) El conteo solo no basta: una
                // carpeta con el numero justo pero la secuencia rota (falta
                // Data0000 y sobra Data0005) desplazaba todo el volumen
                // sin error legible, porque Svod lee por orden de nombre.
                // Exigir exactamente Data0000..Data{count-1}.
                for (int i = 0; i < parts.size(); i++) {
                    String num = Integer.toString(i);
                    while (num.length() < 4) num = "0" + num;
                    String want = "Data" + num;
                    if (!want.equalsIgnoreCase(parts.get(i)[1]))
                        throw new IOException("GoD: data files out of sequence: expected " + want + ", found " + parts.get(i)[1] + " (incomplete copy?)");
                }
                for (String[] part : parts) {
                    // (Ronda 5, auditor F — R5-F2.) Igual que el header: un pfd
                    // null aqui llegaba al constructor Svod y tiraba NPE.
                    ParcelFileDescriptor pfd = cr.openFileDescriptor(DocumentsContract.buildDocumentUriUsingTree(tree, part[0]), "r", SetupActivity.opSignal());
                    if (pfd == null) throw new IOException("GoD: cannot open data file " + part[1]);
                    pfds.add(pfd);
                }
            }
            return new IsoExtractor(new Svod(f.hdr, pfds));
        } catch (IOException | RuntimeException e) {
            // (Ronda 6, auditor F — R6-F3.) Si un openFileDescriptor posterior
            // tira, o el constructor Svod rechaza el contenedor (magia
            // ausente), los pfds ya abiertos quedaban sin cerrar: cada
            // intento fallido dejaba fds abiertos. En exito la propiedad
            // pasa a Svod (su close() los cierra), asi que aqui solo se
            // cierra en el camino de error.
            for (ParcelFileDescriptor q : pfds) {
                if (q != null) { try { q.close(); } catch (IOException ignored) { } }
            }
            throw e;
        }
    }

    private static int depthOf(File f) { int d=0; for (File p=f.getParentFile(); p!=null; p=p.getParentFile()) d++; return d; }
}
