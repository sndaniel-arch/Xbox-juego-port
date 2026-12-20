package com.rexauto.port;
import android.content.ContentResolver;
import android.content.res.AssetFileDescriptor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import android.system.StructPollfd;
import java.io.FileDescriptor;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
/** R14: SAF sequential copy stream that polls the fd, so cancelling
 *  works even when a cloud/pipe provider never writes another byte.
 *  openInputStream() read() blocks forever there and neither the
 *  CancellationSignal nor Thread.interrupt() wakes it. */
public final class SafPollInputStream extends InputStream {
    private final AssetFileDescriptor afd;
    private final FileInputStream in;
    private final FileDescriptor fd;
    private final long declared;
    private final java.util.function.BooleanSupplier cancelled;
    private boolean closed;
    private boolean pollBroken;
    private long remaining = -1; // R17 offset segment cap
    private SafPollInputStream(AssetFileDescriptor afd, FileDescriptor fd, long len,
            java.util.function.BooleanSupplier cancelled) {
        this.afd = afd; this.fd = fd; this.in = new FileInputStream(fd);
        this.declared = len; this.cancelled = cancelled;
    }
    /** Declared length from the SAME open (hint only, may lie). */
    public long declaredLength() { return declared; }
    private void checkCancelled() throws IOException {
        if (cancelled != null && cancelled.getAsBoolean())
            throw new ImportCancelled();
    }
    public static InputStream open(ContentResolver cr, Uri uri) throws IOException {
        return open(cr, uri, null, null);
    }
    /** R15: driver import runs outside SetupActivity ops; it passes its
     *  own cancellation supplier + signal instead of the op globals. */
    public static InputStream open(ContentResolver cr, Uri uri,
            java.util.function.BooleanSupplier cancelled,
            android.os.CancellationSignal signal) throws IOException {
        AssetFileDescriptor afd = cr.openAssetFileDescriptor(uri, "r",
                signal != null ? signal : SetupActivity.opSignal());
        if (afd == null) throw new IOException("cannot open " + uri);
        try {
            // R16: offset streams keep poll/cancel: dup + lseek when
            // seekable; a pipe with offset fails honestly instead of
            // silently degrading to an uncancellable blocking read.
            if (afd.getStartOffset() != 0) {
                // R18: offset segment with unknown declared length
                // has no cap and would over-read past the asset.
                if (afd.getDeclaredLength() < 0)
                    throw new IOException("SAF offset unknown length: download it first");
                ParcelFileDescriptor pfd0 = afd.getParcelFileDescriptor();
                FileDescriptor dup0 = Os.dup(pfd0.getFileDescriptor());
                try { Os.lseek(dup0, afd.getStartOffset(), OsConstants.SEEK_SET); }
                catch (ErrnoException e) {
                    try { Os.close(dup0); } catch (Exception ignored) { }
                    throw new IOException("SAF offset pipe: download it first");
                }
                SafPollInputStream s = new SafPollInputStream(afd, dup0,
                        afd.getDeclaredLength(), cancelled);
                s.remaining = afd.getDeclaredLength();
                return s;
            }
            ParcelFileDescriptor pfd = afd.getParcelFileDescriptor();
            FileDescriptor dup = Os.dup(pfd.getFileDescriptor());
            return new SafPollInputStream(afd, dup, afd.getDeclaredLength(), cancelled);
        } catch (ErrnoException e) {
            try { afd.close(); } catch (IOException ignored) { }
            throw new IOException("dup failed: " + e.getMessage());
        } catch (IOException | RuntimeException e) {
            try { afd.close(); } catch (IOException ignored) { }
            throw e;
        }
    }
    public static long declaredLength(ContentResolver cr, Uri uri) {
        try (AssetFileDescriptor afd = cr.openAssetFileDescriptor(uri, "r",
                SetupActivity.opSignal())) {
            return afd == null ? -1 : afd.getDeclaredLength();
        } catch (Exception e) { return -1; }
    }
    private void awaitReadable() throws IOException {
        if (pollBroken) return;
        StructPollfd p = new StructPollfd();
        p.fd = fd; p.events = (short) OsConstants.POLLIN;
        while (true) {
            if (cancelled != null) checkCancelled();
            else IsoExtractor.checkCancelled();
            int r;
            try { r = Os.poll(new StructPollfd[]{p}, 250); }
            catch (ErrnoException e) {
                if (e.errno == OsConstants.EINTR) continue;
                // R16: never degrade silently to blocking read.
                throw new IOException("SAF poll failed: " + e.getMessage());
            }
            if (r == 0) continue; // R31: waiting is not progress; watchdog must escalate a hung provider
            if ((p.revents & OsConstants.POLLNVAL) != 0)
                throw new IOException("SAF fd invalid (provider died?)");
            // R15: only readable/hangup/error exits the poll loop; a
            // lone POLLPRI would otherwise fall into a blocking read
            // that cancellation can never wake.
            if ((p.revents & (OsConstants.POLLIN | OsConstants.POLLHUP
                    | OsConstants.POLLERR)) != 0) return;
        }
    }
    @Override public int read() throws IOException {
        byte[] one = new byte[1];
        int n = read(one, 0, 1);
        return n < 0 ? -1 : one[0] & 0xFF;
    }
    @Override public int read(byte[] b, int off, int len) throws IOException {
        if (closed) throw new IOException("closed");
        if (len == 0) return 0;
        // R15: declaredLength is a hint, never a cap: a provider that
        // under-declares used to truncate the copy silently and the
        // size check validated against the same lie. Read to real EOF.
        if (remaining == 0) return -1;
        awaitReadable();
        int want = remaining > 0 ? (int) Math.min(len, remaining) : len;
        int n = in.read(b, off, want);
        if (n > 0) { SetupActivity.touchOp(); if (remaining > 0) remaining -= n; }
        return n;
    }
    @Override public long skip(long n) throws IOException {
        long skipped = 0; byte[] buf = new byte[8192];
        while (skipped < n) {
            int r = read(buf, 0, (int) Math.min(buf.length, n - skipped));
            if (r < 0) break;
            skipped += r;
        }
        return skipped;
    }
    @Override public void close() throws IOException {
        if (closed) return; closed = true;
        // FileInputStream(FileDescriptor) is not the fd owner on Android:
        // in.close() leaves our Os.dup() open. Close it here, or every SAF
        // copy leaks one fd and a cancelled pipe provider never sees EPIPE.
        try { in.close(); } finally {
            try { if (fd.valid()) Os.close(fd); }
            catch (ErrnoException e) { android.util.Log.w("SafPollInputStream", "dup close failed", e); }
            finally { afd.close(); }
        }
    }
}
