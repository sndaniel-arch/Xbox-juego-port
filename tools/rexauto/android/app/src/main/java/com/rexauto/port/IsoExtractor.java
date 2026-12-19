package com.rexauto.port;

import android.content.ContentResolver;
import android.net.Uri;
import android.os.ParcelFileDescriptor;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.channels.FileChannel;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;

/**
 * Xbox 360 disc image (GDFX / XDVDFS) extractor; also the extraction engine for GoD via StfsExtractor.Svod - a Java port of the reader in
 * rexauto's extract.py. Handles plain ISOs and the usual redump/XGD offsets.
 * Also copies a bare default.xex or a folder pick through unchanged.
 */
public final class IsoExtractor {
    private static final byte[] GDFX_MAGIC = "MICROSOFT*XBOX*MEDIA".getBytes();
    private static final long[] BASES = {0L, 0xFD90000L, 0x2080000L, 0x18300000L, 0xB000L};
    private static final int SECTOR = 0x800;

    public interface Progress {
        void onProgress(String status, long doneBytes, long totalBytes);
    }

    public static final class Entry {
        final String rel; final long sector; final long size;
        Entry(String rel, long sector, long size) { this.rel = rel; this.sector = sector; this.size = size; }
    }

    /** Random-access source of 2 KB GDFX sectors (plain ISO or an SVOD/GoD layout). */
    public interface SectorSource {
        void read(long sector, ByteBuffer dst) throws IOException;
        /** Volume descriptor if the layout knows where it is (SVOD); null = sector 32. */
        default ByteBuffer volumeDescriptor() throws IOException { return null; }
        void close();
    }

    private final SectorSource src;

    /** Cancellation checkpoint shared by every extractor/copy path.
     *  Set by SetupActivity for the duration of one operation (the
     *  single-operation guard makes a static safe); checked between
     *  chunks, never by interrupting a blocked SAF read. */
    private static volatile java.util.function.BooleanSupplier sCancelCheck;
    public static void setCancelCheck(java.util.function.BooleanSupplier c) { sCancelCheck = c; }
    public static void checkCancelled() {
        java.util.function.BooleanSupplier c = sCancelCheck;
        if (c != null && c.getAsBoolean()) throw new ImportCancelled();
    }

    IsoExtractor(SectorSource src) { this.src = src; }

    /** Opens a content:// or file path as an ISO; returns null if it is not GDFX. */
    public static IsoExtractor open(ContentResolver cr, Uri uri) throws IOException {
        ParcelFileDescriptor pfd = cr.openFileDescriptor(uri, "r", SetupActivity.opSignal());
        if (pfd == null) throw new IOException("cannot open " + uri);
        FileChannel ch = new FileInputStream(pfd.getFileDescriptor()).getChannel();
        try {
            if (ch.size() == 0) throw new IOException(
                "Ese archivo viene de un proveedor que no permite leerlo por partes. Descárgalo primero a tu teléfono y elige la copia local.");
            for (long b : BASES) {
                if (b + 0x10000 + 20 > ch.size()) continue;
                ByteBuffer m = ByteBuffer.allocate(20);
                // (Caza ronda 6, A4-R6-09.) El retorno de ch.read se
                // ignoraba: una lectura corta dejaba ceros al final del
                // buffer, la magia no casaba y un ISO truncado se
                // reportaba como "no es ISO" (err_not_iso). Misma
                // convencion que el camino de sectores (R7-F3): leer
                // hasta llenar y tirar en lectura corta.
                while (m.hasRemaining()) { if (ch.read(m, b + 0x10000 + m.position()) <= 0) break; }
                if (m.hasRemaining()) throw new IOException("short read at offset 0x" + Long.toHexString(b + 0x10000) + " (truncated ISO?)");
                if (java.util.Arrays.equals(m.array(), GDFX_MAGIC)) {
                    final long base = b;
                    return new IsoExtractor(new SectorSource() {
                        @Override public void read(long sector, ByteBuffer dst) throws IOException {
                            long off = base + sector * SECTOR;
                            while (dst.hasRemaining()) {
                                int n = ch.read(dst, off + dst.position());
                                if (n <= 0) break;
                            }
                            // (Ronda 7, auditor F — R7-F3.) Un ISO truncado
                            // dejaba el resto del sector a ceros (el buffer
                            // se aloca a ceros) y extractAll() los escribia
                            // como si fueran datos reales: el default.xex
                            // salia con la longitud correcta pero relleno de
                            // ceros, y el fallo solo aparecia despues como
                            // err_xex_unreadable. El camino GoD (Svod.read)
                            // SI tira en lectura corta; este era el unico
                            // SectorSource que tragaba el truncado en silencio.
                            if (dst.hasRemaining()) throw new IOException("short read at sector " + sector + " (truncated ISO?)");
                        }
                        @Override public void close() { try { ch.close(); pfd.close(); } catch (IOException ignored) { } }
                    });
                }
            }
        } catch (IOException | RuntimeException e) {
            // (Ronda 6, auditor F — R6-F1.) ch.size()/ch.read() pueden tirar
            // a mitad del escaneo (I/O del provider SAF): sin este catch el
            // canal y el ParcelFileDescriptor quedaban abiertos en cada
            // intento fallido. En exito el return de dentro no pasa por
            // aqui: el SectorSource devuelto es quien los cierra.
            try { ch.close(); } catch (IOException ignored) { }
            try { pfd.close(); } catch (IOException ignored) { }
            throw e;
        }
        ch.close();
        pfd.close();
        return null;
    }

    static boolean isGdfxMagic(ByteBuffer b) {
        if (b.limit() < 20) return false;
        for (int i = 0; i < 20; i++) if (b.get(i) != GDFX_MAGIC[i]) return false;
        return true;
    }

    private ByteBuffer readSector(long sector, int nbytes) throws IOException {
        ByteBuffer buf = ByteBuffer.allocate(nbytes).order(ByteOrder.LITTLE_ENDIAN);
        src.read(sector, buf);
        buf.flip();
        return buf;
    }

    public List<Entry> list() throws IOException {
        ByteBuffer vd = src.volumeDescriptor();
        if (vd == null) vd = readSector(32, SECTOR);
        vd.order(ByteOrder.LITTLE_ENDIAN);
        if (!isGdfxMagic(vd)) throw new IOException("no GDFX volume (unsupported layout)");
        // (Hunt v1.4.6 ronda 4, A4-R4-12.) A truncated GoD volume
        // descriptor (magic present, fewer than 0x1C bytes) made the two
        // getInt() calls below throw BufferUnderflowException (unchecked)
        // instead of a clean "truncated file" error. The plain-ISO path
        // already throws IOException on a short sector read (R7-F3); the
        // SVOD descriptor is built with a break-on-short-read loop, so
        // guard the length here too (Svod's constructor guards its own
        // build as well).
        if (vd.remaining() < 0x1C) throw new IOException("truncated volume descriptor");
        long rootSector = vd.getInt(0x14) & 0xFFFFFFFFL;
        long rootSize = vd.getInt(0x18) & 0xFFFFFFFFL;
        List<Entry> out = new ArrayList<>();
        walkVisits = 0; // R29 per-list cap
        walk(rootSector, rootSize, "", out, 0, 0);
        return out;
    }

    // Total directory buffers retained along one recursion path, in bytes.
    // (Caza ronda 6, A4-R6-10.) Cada nivel alocaba hasta 64 MiB y el buffer
    // del padre se retiene mientras se recorre el hijo: 16 niveles x 64 MiB
    // son ~1 GiB transitorio en un ISO corrupto con rootSize cerca del tope.
    // El tope por nivel se mantiene; este presupuesto TOTAL acota el peor
    // caso a 128 MiB retenidos en un camino. Un ISO real tiene directorios
    // de KiB, asi que el tope no muerde en datos sanos. El OOM no esta
    // probado: el arreglo es acotar, no demostrarlo.
    private static final long WALK_TOTAL_BUDGET = 128L << 20;

    private int walkVisits;
    private void walk(long sector, long size, String prefix, List<Entry> out, int depth, long retained) throws IOException {
        if (++walkVisits > 65536) throw new IOException("ISO too many directories");
        if (depth > 16 || size > (64L << 20)) throw new IOException("ISO directory too deep or too large");
        if (size <= 0) return;
        int n = (int) ((size + 0x7FF) & ~0x7FFL);
        if (retained + n > WALK_TOTAL_BUDGET) throw new IOException("ISO directory budget exceeded (truncated or corrupt)");
        ByteBuffer d = readSector(sector, n);
        HashSet<Integer> seen = new HashSet<>();
        ArrayDeque<Integer> stack = new ArrayDeque<>();
        stack.push(0);
        while (!stack.isEmpty()) {
            checkCancelled();
            if (out.size() > 65536) throw new IOException("ISO too many entries");
            int pos = stack.pop();
            if (!seen.add(pos)) continue;
            if (seen.size() > 65536) throw new IOException("ISO too many entries"); // R30 OOM cap
            int o = pos * 4;
            if (o + 0x0E > d.limit()) continue;
            int left = d.getShort(o) & 0xFFFF, right = d.getShort(o + 2) & 0xFFFF;
            long sec = d.getInt(o + 4) & 0xFFFFFFFFL, sz = d.getInt(o + 8) & 0xFFFFFFFFL;
            int attr = d.get(o + 0x0C) & 0xFF, nlen = d.get(o + 0x0D) & 0xFF;
            if (o + 0x0E + nlen > d.limit()) continue;
            byte[] nb = new byte[nlen];
            for (int i = 0; i < nlen; i++) nb[i] = d.get(o + 0x0E + i);
            String name = new String(nb, java.nio.charset.StandardCharsets.ISO_8859_1);
            if (left != 0 && left != 0xFFFF) stack.push(left);
            if (right != 0 && right != 0xFFFF) stack.push(right);
            if (name.isEmpty() || name.equals(".") || name.equals("..") || name.contains("/") || name.contains("\\")) continue;
            String rel = prefix.isEmpty() ? name : prefix + "/" + name;
            if ((attr & 0x10) != 0) {
                if (sz > 0) walk(sec, sz, rel, out, depth + 1, retained + n);
            } else {
                out.add(new Entry(rel, sec, sz));
            }
        }
    }

    /** Extracts everything into dest; returns the path of default.xex or null. */
    public File extractAll(File dest, Progress progress) throws IOException {
        List<Entry> files = list();
        long total = 0;
        for (Entry e : files) {
            total = Math.addExact(total, e.size);
            if (total > (16L << 30)) throw new IOException("ISO: total extraído supera 16 GiB (imagen corrupta)");
            if (e.sector < 0 || e.size < 0) throw new IOException("ISO: entrada inválida " + e.rel);
        }
        long done = 0;
        File xex = null;
        java.util.Set<String> seenPaths = new java.util.HashSet<>();
        byte[] chunk = new byte[1 << 20];
        for (Entry e : files) {
            checkCancelled();
            // R18: never trust import markers shipped in the image.
            if (new File(e.rel).getName().startsWith(".import-")) continue;
            File out = new File(dest, e.rel);
            // (Caza ronda 6, A4-R6-06.) startsWith sin separador dejaba
            // pasar un hermano con prefijo (game-evil pasa como game):
            // exigir el separador tras el destino.
            if (!out.getCanonicalPath().startsWith(dest.getCanonicalPath() + File.separator)) throw new IOException("ISO: ruta fuera de destino " + e.rel);
            if (!seenPaths.add(e.rel.toLowerCase(java.util.Locale.US))
                        || !seenPaths.add((e.rel + ".part").toLowerCase(java.util.Locale.US)))
                throw new IOException("duplicate file in image: " + e.rel);
            if ((out.getName().equalsIgnoreCase("default.xex") || out.getName().toLowerCase(java.util.Locale.US).endsWith(".ipk")) && e.size <= 0)
                throw new IOException("default.xex declares 0 bytes in the image");
            File parent = out.getParentFile();
            if (parent != null && !parent.isDirectory() && !parent.mkdirs()) throw new IOException("mkdir " + parent);
            {
                File tmpOut = new File(parent, out.getName() + ".part");
                try (FileOutputStream os = new FileOutputStream(tmpOut)) {
                    long remaining = e.size, sec = e.sector;
                    while (remaining > 0) {
                        checkCancelled();
                        int n = (int) Math.min(chunk.length, remaining);
                        int padded = (n + 0x7FF) & ~0x7FF;
                        ByteBuffer b = readSector(sec, padded);
                        os.write(b.array(), 0, n);
                        remaining -= n;
                        sec += padded / SECTOR;
                        done += n;
                        if (progress != null) progress.onProgress(e.rel, done, total);
                    }
                    os.flush(); os.getFD().sync();
                }
                if (tmpOut.length() != e.size) throw new IOException("truncated file " + e.rel + ": wrote " + tmpOut.length() + " of " + e.size + " bytes");
                if (out.exists() && !out.delete()) throw new IOException("cannot replace " + e.rel);
                if (!tmpOut.renameTo(out)) throw new IOException("cannot install " + e.rel);
            }
            if (out.getName().equalsIgnoreCase("default.xex") && (xex == null || depthOf(out) < depthOf(xex))) xex = out;
        }
        return xex;
    }

    public void close() { src.close(); }

    /** Plain stream copy used for a picked default.xex / loose files. */
    public static void copyStream(InputStream in, File dest) throws IOException {
        copyStream(in, dest, null);
    }
    public static void copyStream(InputStream in, File dest, Progress progress) throws IOException {
        File parent = dest.getParentFile();
        if (parent != null) parent.mkdirs();
        try (FileOutputStream out = new FileOutputStream(dest)) {
            byte[] buf = new byte[1 << 20];
            int n; long done = 0;
            while ((n = in.read(buf)) != -1) {
                checkCancelled(); done += n;
                if (done > (16L << 30)) throw new IOException("copia supera 16 GiB");
                if ((done & ((64L << 20) - 1)) < n && dest.getParentFile() != null
                        && dest.getParentFile().getUsableSpace() < (256L << 20))
                    throw new IOException("sin espacio libre suficiente");
                out.write(buf, 0, n);
                if (progress != null) progress.onProgress(dest.getName(), done, -1);
            }
            out.flush(); out.getFD().sync(); // R24 fsync extracted copy
        }
    }

    private static int depthOf(File f) { int d=0; for (File p=f.getParentFile(); p!=null; p=p.getParentFile()) d++; return d; }
}
