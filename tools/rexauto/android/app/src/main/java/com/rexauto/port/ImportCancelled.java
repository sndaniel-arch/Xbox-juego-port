package com.rexauto.port;

/** User-requested import cancellation. RuntimeException on purpose:
 *  several scan/copy paths catch IOException/Exception per file and
 *  would swallow a checked cancellation and keep going. */
public final class ImportCancelled extends RuntimeException {
    public ImportCancelled() { super("import cancelled"); }
}
