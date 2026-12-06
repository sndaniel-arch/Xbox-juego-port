package com.rexauto.port;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;

/**
 * R35-B ("Compartir log"): ContentProvider de solo lectura que sirve
 * exactamente un fichero — el ZIP bajo demanda del registro del runtime —
 * a los destinos de ACTION_SEND (WhatsApp, Gmail, Drive...).
 *
 * Por qué un provider escrito a mano y no androidx FileProvider: este
 * proyecto no tiene ninguna dependencia androidx y sus builds corren
 * --offline contra tools/local-maven, que no contiene androidx.core
 * (solo androidx/databinding, de AGP). Añadir la dependencia rompería
 * la resolución offline del build FULL. Este provider usa solo APIs del
 * framework (minSdk 28; ContentProvider, ParcelFileDescriptor y
 * MatrixCursor existen desde API 1) y su allowlist es un único fichero,
 * así que no hay XML <paths> que se pueda equivocar. Ver el diseño
 * R35-B §2.2 y el apéndice con la variante FileProvider (no recomendada
 * para R35: exige sembrar androidx.core en tools/local-maven, paso no
 * verificado).
 */
public final class LogZipProvider extends ContentProvider {

    /** Sufijo de autoridad; la autoridad completa es <package>.logprovider. */
    public static final String AUTHORITY_SUFFIX = ".logprovider";

    /** Única ruta servida: content://<authority>/log.zip */
    public static final String ZIP_PATH = "log.zip";

    /** URI content:// del ZIP, construida con el package real de la app. */
    public static Uri zipUri(Context context) {
        return new Uri.Builder()
                .scheme("content")
                .authority(context.getPackageName() + AUTHORITY_SUFFIX)
                .path(ZIP_PATH)
                .build();
    }

    /** El fichero que sirve este provider: <cacheDir>/<PROJECT>-log.zip. */
    public static File zipFile(Context context) {
        return new File(context.getCacheDir(), BuildConfig.PROJECT + "-log.zip");
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    /**
     * Resuelve la URI al único fichero permitido. Cualquier otra autoridad,
     * ruta o fichero inexistente es FileNotFoundException: este provider
     * no sirve nada fuera del ZIP del registro.
     */
    private File resolve(Uri uri) throws FileNotFoundException {
        Context ctx = getContext();
        if (ctx == null) throw new FileNotFoundException("sin contexto");
        String expectedAuthority = ctx.getPackageName() + AUTHORITY_SUFFIX;
        if (!expectedAuthority.equals(uri.getAuthority())) {
            throw new FileNotFoundException("autoridad no válida");
        }
        if (!("/" + ZIP_PATH).equals(uri.getPath())) {
            throw new FileNotFoundException("ruta no válida");
        }
        File f = zipFile(ctx);
        if (!f.isFile()) throw new FileNotFoundException("el ZIP no existe");
        return f;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (mode != null && !mode.equals("r")) {
            throw new FileNotFoundException("solo lectura");
        }
        return ParcelFileDescriptor.open(resolve(uri), ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection,
                        String[] selectionArgs, String sortOrder) {
        File f;
        try {
            f = resolve(uri);
        } catch (FileNotFoundException e) {
            // Sin fichero no hay filas que devolver; el share solo se lanza
            // después de crear el ZIP, así que esto no debería pasar.
            return new MatrixCursor(new String[]{
                    OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        }
        MatrixCursor c = new MatrixCursor(new String[]{
                OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        c.addRow(new Object[]{f.getName(), f.length()});
        return c;
    }

    @Override
    public String getType(Uri uri) {
        return "application/zip";
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection,
                      String[] selectionArgs) {
        throw new UnsupportedOperationException();
    }
}
