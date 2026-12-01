"""crosscheck_static.py -- chequeo generalizado de ayudantes static (leccion run #30, 2026-11-23).

Un ayudante `static` (local a su .cpp) replicado por archivo: todo .cpp
que lo llama debe llevar su propia copia, definida ANTES del primer uso.
El coordinador lo verificaba con /tmp/crosscheck.py (perdido: /tmp se
borro en la ronda siguiente). Esta version vive en ~/workspace/ junto a
check_push.py y check_wc_sync.py para que no se pierda otra vez
(ronda 23, A5-R23-06).


Un ayudante `static` (local a su .cpp) replicado por archivo: todo .cpp
que lo llama debe llevar su propia copia, definida ANTES del primer uso.
El coordinador lo verificaba con /tmp/crosscheck.py (perdido: /tmp se
borro). Este prototipo re-deriva la idea: definiciones static por
fichero, llamadas sin calificar por fichero, y exencion para `static
inline` con cuerpo en un header incluido por el fichero que llama.
Uso: python3 crosscheck_static.py [raiz-src]
Sale 0 si ningun .cpp llama a un static sin copia local; sale 1 con la
lista de avisos en caso contrario (puerta: correr antes de pushear un
lote que replique ayudantes static). Por defecto escanea el arbol SDK
local (tools/rexauto/android/sdk/rexglue-sdk/src).
Verificado en R23: 0 avisos sobre el arbol SDK @ cd5d3ab (340 .cpp,
108 nombres static) y 1 aviso sobre un arbol sintetico con el caso
run #30 (caller sin copia local de GuestRangeWritable).
"""
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else
            "/home/hatch/workspace/col-recomp/tools/rexauto/android/sdk/rexglue-sdk/src")

KEYWORDS = {"if", "for", "while", "switch", "return", "sizeof", "catch",
            "else", "do", "case", "static_cast", "dynamic_cast",
            "reinterpret_cast", "const_cast", "new", "delete"}

DEF_RE = re.compile(
    r"(?m)^[ \t]*static[ \t]+(?:inline[ \t]+)?"
    r"(?:[^\s=;(){}\[\]#]+[ \t]+)+?"
    r"(?:[*&]*[ \t]*)(\w+)[ \t]*\(")
# (Ronda 28, A5-R28-07.) El tipo era `(?:[\w:<>*&]+[ \t]+)+?`: un `*`
# pegado al nombre (`static char *foo(`) se tragaba el nombre dentro
# del atomo (`*foo` es un solo token de esa clase) y las comas de
# plantillas (`static std::pair<A, B> foo(`) no cabian en la clase, asi
# que esas definiciones no entraban en `defs` y un .cpp que las llamara
# sin copia local pasaba en verde (el mismo falso negativo que el run
# #30 para GuestRangeWritable, pero en el otro sentido: el dueno no se
# ve). El atomo es ahora una ristra maximal sin blancos ni `(`/`)`/`=`/
# `;`/`{`/`}`/`[`/`]`/`#` (cubre `char*`, `std::vector<Foo*>`,
# `std::map<int, std::string>`, `Builder>&`); entre el tipo y el nombre
# puede haber `*`/`&` pegados al nombre (`void *foo`). El `=` excluido
# impide casar una inicializacion de variable (`static const int x =
# foo();`) y un puntero a funcion (`static int (*fp)(...)`) no casa.
# OJO RENDIMIENTO (dos trampas cazadas al verificar este arreglo): (1)
# un tipo perezoso generico (`[^\n=;()]+?`) colgaba ANY_DEF_RE >300 s
# en render_target_cache.cpp (el `[^;]*` de la cola re-escanea hasta el
# siguiente `;` por cada falso inicio); (2) un atomo con la coma dentro
# de la clase y un sufijo opcional (`[\w:<>\,\[\]]+(?:[*&>,]+)?`)
# tambien se colgaba (>2 s en UNA sola linea de xam_locale.cpp:121,
# una fila de numeros `2, 6, 5, ...`: la coma podia ir en la palabra o
# en el sufijo y las combinaciones explotaban). La ristra maximal no
# tiene esa ambiguedad (su longitud la fija el blanco siguiente) y el
# arbol entero vuelve a ~5 s (el viejo tardaba ~11 s).
# Cualquier definicion de funcion en el fichero (static o no): una
# definicion NO-static con el mismo nombre (p. ej. la variante _win de
# ExceptionHandlerCallback / ThreadStartRoutine, o la sobrecarga de 1
# argumento de LevelColor en ui.cpp) exime al fichero -- el peligro
# solo existe cuando el nombre SOLO existe como static en otro .cpp.
# Una definicion lleva `{` tras el `)` en la misma linea; una llamada
# lleva `;` (el `[^;]*` la excluye) y un `return Foo(` no casa porque
# `return` no es un tipo... se rechaza ademas si la palabra previa al
# nombre es una keyword.
ANY_DEF_RE = re.compile(
    r"(?m)^[ \t]*(?:static[ \t]+)?(?:inline[ \t]+)?"
    r"(?:[^\s=;(){}\[\]#]+[ \t]+)+?"
    r"(?:[*&]*[ \t]*)(\w+)[ \t]*\([^;]*\)[ \t]*\{")
CALL_RE = re.compile(r"(?<![\w:.>])([A-Za-z_]\w*)[ \t]*\(")
# (Ronda 25, A5-R25-07.) Anclado al inicio de linea: sin el ancla, un
# `#include` dentro de un comentario // (5 ficheros reales lo traen,
# p. ej. memory_posix.cpp:73) contaba como include real y eximia
# llamadas que no debian eximirse (falso negativo). Con el ancla, una
# linea que empieza por `//` ya no casa. (Un #include dentro de un
# bloque /* */ seguiria contando: 0 ocurrencias en el arbol real, y
# ahi el arreglo seria escanear los includes desde el texto sin
# comentarios; queda como limite conocido.)
INCLUDE_RE = re.compile(r'(?m)^[ \t]*#[ \t]*include[ \t]*["<]([^">]+)[">]')
HEADER_DEF_RE = re.compile(
    r"static[ \t]+inline[ \t]+(?:[^\s=;(){}\[\]#]+[ \t]+)+?"
    r"(?:[*&]*[ \t]*)(\w+)[ \t]*\(")


def _include_is_real(stripped, m):
    """True si el #include casado en el texto crudo es codigo real.

    (Ronda 31, A5-R31-06.) INCLUDE_RE sobre el texto crudo contaba un
    #include dentro de un bloque /* */ como include real (falso
    negativo: eximia llamadas que no debia eximir; verificado en
    sintetico: un #include en linea propia dentro de /* */ dejaba
    a.cpp con 0 avisos). strip() ya vacia comentarios y strings a
    espacios conservando posiciones (misma longitud): si la palabra
    `include` del match sigue intacta en el texto limpio, la directiva
    es codigo; si se vacio, estaba dentro de un comentario o un string.
    No se corre INCLUDE_RE sobre el texto limpio: strip() vacia
    tambien las comillas y `"helpers.h"` dejaria de casar (75 ficheros
    del arbol perderian sus includes entrecomillados, medido)."""
    g = m.group(0)
    h = g.index("#")
    k = g.index("include")
    return (stripped[m.start() + h] == "#"
            and stripped[m.start() + k:m.start() + k + 7] == "include")


def strip(s):
    # (Ronda 25, A5-R25-06.) Maquina de estados en vez de regex: los
    # regex no distinguen un `//` dentro de un raw string R"(...)" de
    # un comentario real, ni un `'` separador de digitos (10'000'000)
    # de un literal char -- en ambos casos el regex se tragaba codigo
    # de la misma linea y ocultaba llamadas (falsos negativos; el
    # arbol real trae raw strings en 11 ficheros y separadores de
    # digitos en 2). La maquina recorre el texto una sola vez y vacia
    # comentarios (// y /* */), strings "..." (con escapes), chars
    # '...' (con escapes) y raw strings R"delim(...)delim" (prefijos
    # u8/u/U/L); un `'` entre dos digitos es separador y no abre un
    # char. Todo lo vaciado se sustituye por espacios (saltos de linea
    # conservados) para no mover los numeros de linea. Un string o
    # char sin cerrar solo se vacia hasta el fin de linea (como el
    # regex viejo, que era lineal): nunca se traga el resto del
    # fichero.
    out = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        two = s[i:i + 2]
        if two == "//":
            # (Ronda 32, A5-R32-05.) Fase 2 de C++ (line splicing): una
            # `//` terminada en `\` continua el comentario en la linea
            # siguiente (la `\` + salto se borran antes de nada). La
            # rama vieja cortaba en el primer `\n` y el texto de la
            # linea siguiente contaba como codigo: un `(` sin cerrar
            # ahi parecia una llamada fantasma (y un `{` sin cerrar,
            # un falso positivo de corchetes en la puerta). El salto
            # consumido se conserva como `\n` para no mover las
            # lineas. Tambien con `\\` final: la fase 2 borra la
            # segunda `\` + salto y el comentario sigue continuando.
            while True:
                while i < n and s[i] != "\n":
                    out.append(" ")
                    i += 1
                if i < n and i > 0 and s[i - 1] == "\\":
                    out.append("\n")
                    i += 1
                    continue
                break
        elif two == "/*":
            out.append(" ")
            out.append(" ")
            i += 2
            while i < n and s[i:i + 2] != "*/":
                out.append("\n" if s[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append(" ")
                out.append(" ")
                i += 2
        elif c == '"':
            pre = s[max(0, i - 4):i]
            m = re.search(r"(?<![A-Za-z0-9_])(u8R|uR|UR|LR|R)$", pre)
            if m:
                dstart = i + 1
                dend = s.find("(", dstart, dstart + 17)
                delim = s[dstart:dend] if dend > 0 else None
                if (delim is not None
                        and all(ch not in " ()\\" for ch in delim)):
                    term = ")" + delim + '"'
                    tend = s.find(term, dend + 1)
                    if tend >= 0:
                        for t in range(len(m.group(1))):
                            out[len(out) - 1 - t] = " "
                        for k in range(i, tend + len(term)):
                            out.append("\n" if s[k] == "\n" else " ")
                        i = tend + len(term)
                        continue
            # String normal (o raw mal formado: se trata como string).
            out.append(" ")
            i += 1
            while i < n and s[i] != '"' and s[i] != "\n":
                if s[i] == "\\":
                    out.append(" ")
                    i += 1
                    if i < n:
                        out.append(" " if s[i] != "\n" else "\n")
                        i += 1
                else:
                    out.append("\n" if s[i] == "\n" else " ")
                    i += 1
            if i < n and s[i] == '"':
                out.append(" ")
                i += 1
        elif c == "'":
            # (Ronda 30, A5-R30-06.) Separador de digitos hex tambien:
            # 0xFFFF'FFFF (xam_user.cpp:955) no lo cubria .isdigit()
            # (la F no es digito decimal) y el ' abria un char que se
            # tragaba el resto de la linea (con parada en fin de
            # linea, asi que el dano era local: en vivo se comia el )
            # del static_cast, sin llamada en el trozo, y el arbol
            # sigue en 0 avisos). Sin el arreglo, una llamada tras un
            # separador hex en la misma linea se perderia: falso
            # negativo latente. Simetrico a A5-R30-04 en check_push.
            if (i > 0 and i + 1 < n
                    and s[i - 1] in "0123456789abcdefABCDEF"
                    and s[i + 1] in "0123456789abcdefABCDEF"):
                # Separador de digitos (10'000'000): no abre un char.
                out.append(c)
                i += 1
            else:
                out.append(" ")
                i += 1
                while i < n and s[i] != "'" and s[i] != "\n":
                    if s[i] == "\\":
                        out.append(" ")
                        i += 1
                        if i < n:
                            out.append(" " if s[i] != "\n" else "\n")
                            i += 1
                    else:
                        out.append("\n" if s[i] == "\n" else " ")
                        i += 1
                if i < n and s[i] == "'":
                    out.append(" ")
                    i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)

# (Ronda 32, A5-R32-11.) El escaneo vivia a nivel superior: importar
# el modulo (p. ej. un harness que quiere usar strip()/DEF_RE) lo
# ejecutaba entero y terminaba en sys.exit. Ahora vive en main() y
# solo corre con `python3 crosscheck_static.py ...` (misma salida y
# mismo codigo de salida que antes).
def main():
    headers = {}
    for h in ROOT.rglob("*.h"):
        headers[h.name] = h

    defs = {}   # name -> set(files with a static def)
    calls = {}  # file -> set(names called)
    includes = {}  # file -> set(header basenames included)
    files = sorted(ROOT.rglob("*.cpp"))
    for f in files:
        raw_text = f.read_text(errors="replace")
        src = strip(raw_text)
        defs_here = set(DEF_RE.findall(src))
        # Definiciones locales en cualquier forma (static o no).
        local_any = set()
        for m in ANY_DEF_RE.finditer(src):
            local_any.add(m.group(1))
        for n in defs_here:
            defs.setdefault(n, set()).add(f)
        called = set()
        for m in CALL_RE.finditer(src):
            n = m.group(1)
            if n not in KEYWORDS and n not in defs_here and n not in local_any:
                called.add(n)
        calls[f] = called
        includes[f] = {Path(m.group(1)).name for m in INCLUDE_RE.finditer(raw_text)
                       if _include_is_real(src, m)}

    flags = []
    for f, called in calls.items():
        for n in sorted(called):
            owners = defs.get(n)
            if not owners or f in owners:
                continue
            # Exencion: static inline con cuerpo en un header incluido.
            exempt = False
            for hb in includes[f]:
                h = headers.get(hb)
                if h and n in HEADER_DEF_RE.findall(strip(h.read_text(errors="replace"))):
                    exempt = True
                    break
            if not exempt:
                flags.append((f, n, sorted(o.relative_to(ROOT) for o in owners)))

    print(f"ficheros .cpp: {len(files)} | nombres static definidos: {len(defs)}")
    print(f"avisos: {len(flags)}")
    for f, n, owners in flags:
        print(f"  {f.relative_to(ROOT)}: llama a {n} sin definicion local (definido en: {', '.join(str(o) for o in owners[:3])}{' ...' if len(owners) > 3 else ''})")
    return 1 if flags else 0


if __name__ == "__main__":
    sys.exit(main())
