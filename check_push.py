#!/usr/bin/env python3
"""Puerta de verificacion antes de pushear (Aurora Player).

check_kotlin.py solo mira corchetes. Los errores que nos tumbaron
los runs #213, #219, #225 y #229 eran de otro tipo, y todos se
pueden cazar en local ANTES de subir:

  1. Argumento nombrado duplicado en una misma llamada
     (#229: dos `modifier =` en el mismo FlowRow).
  2. @Composable mal puesto: dos seguidas, o una que no va seguida
     de un `fun` (#219: ProvidersDialog con dos @Composable y
     SettingsHome sin ninguno).
  3. Imports que faltan para cosas que ya nos mordieron
     (#213: extensiones Json obj/arr/str/double; #209:
     booleanPreferencesKey; Fase 1b: withStyle; spec 003:
     drawIntoCanvas).

Uso: python3 check_push.py archivo1.kt archivo2.kt ...
Sale 0 si todo pasa; si no, lista cada problema con archivo:linea.
No compila nada: es un escaneo de texto, rapido y sin Gradle.
Para .py se comprueba ademas la sintaxis con compile() (sin ejecutar
nada): un error de sintaxis o de indentacion en la guardia pasaba esta
puerta y moria en CI tras ~19 min de codegen (el paso de guardia corre
despues del codegen; ronda 22, A5-R22-01).
Para CMakeLists.txt/.cmake se comprueba ademas el balance de bloques
if/endif, foreach/endforeach, ...: check_brackets solo cuenta
parentesis y el run #29 murio en configure con 7 if / 6 endif
(ronda 23, A5-R23-02).
"""
import os
import re
import sys

# (identificador usado, import que debe existir, donde nos mordio)
REQUIRED_IMPORTS = [
    ("booleanPreferencesKey", "androidx.datastore.preferences.core.booleanPreferencesKey", "#209"),
    ("withStyle", "androidx.compose.ui.text.withStyle", "Fase 1b"),
    ("drawIntoCanvas", "androidx.compose.ui.graphics.drawscope.drawIntoCanvas", "spec 003"),
    ("applyTo", "com.aurora.player.model.applyTo", "#240"),
    # Context como TIPO (parametro `context: Context`): LocalContext
    # no cuenta (\b no casa dentro de LocalContext) y `context` en
    # minuscula tampoco. Nos mordio en #299 (warmAlbumArtCache).
    ("Context", "android.content.Context", "#299"),
]
# Extensiones Json de online/Json.kt: si el archivo NO es de ese
# paquete y usa obj(/arr(/str(/double(/long(/bool(, necesita import.
JSON_EXTS = ["obj", "arr", "str", "double", "long", "bool"]


def _shell_subst_end(src, i, closer):
    """Indice justo despues del cierre de una sustitucion shell.

    (Ronda 28, A5-R28-06.) La sustitucion empieza en src[i-2:i]
    ('$(' con closer ')' o '${' con closer '}'). Se busca el cierre
    respetando comillas simples/dobles, sustituciones anidadas
    $(...)/${...} y parentesis/llaves de codigo; una contrabarra fuera
    de comillas simples escapa el caracter siguiente. Devuelve -1 si
    no hay cierre (sustitucion sin terminar: quien llama usa el
    comportamiento viejo, nunca peor)."""
    stack = [closer]
    in_s = False
    in_d = False
    n = len(src)
    while i < n:
        c = src[i]
        if c == "\\" and not in_s:
            i += 2
            continue
        if in_s:
            if c == "'":
                in_s = False
            i += 1
            continue
        if in_d:
            if c == '"':
                in_d = False
            elif c == "$" and i + 1 < n and src[i + 1] == "(":
                stack.append(")")
                i += 2
                continue
            elif c == "$" and i + 1 < n and src[i + 1] == "{":
                stack.append("}")
                i += 2
                continue
            i += 1
            continue
        if c == "'":
            in_s = True
        elif c == '"':
            in_d = True
        elif c == "$" and i + 1 < n and src[i + 1] == "(":
            stack.append(")")
            i += 2
            continue
        elif c == "$" and i + 1 < n and src[i + 1] == "{":
            stack.append("}")
            i += 2
            continue
        elif c == "(":
            stack.append(")")
        elif c == "{":
            stack.append("}")
        elif c in (")", "}"):
            if not stack:
                return -1
            if c != stack.pop():
                return -1
            if not stack:
                return i + 1
        i += 1
    return -1


def _cmake_bracket_end(src, i):
    """Indice tras el cierre de un argumento/comentario con corchetes
    de CMake que empieza en src[i], o None si no empieza uno.

    (Ronda 30, A5-R30-09.) Formas: [[...]] y [=[...]=] (argumento) y
    #[[...]] y #[=[...]=] (comentario). Dentro no hay escapes ni
    strings (una " es texto literal) y el cierre es ] + los mismos =
    + ]. Sin esto, la " de un [[\\"item\\": ...]] abria un string
    fantasma (cli11/examples :26) y el cuerpo de un #[[ ... ]] se
    contaba como codigo (CPM.cmake :27, FindSdlAndroid :51/:54). Sin
    cierre, se devuelve None y la rama normal decide (nunca se traga
    el resto del fichero a ciegas).
    (Ronda 31, A5-R31-02.) La rama [ exige inicio de argumento (ver
    abajo); la rama # no: #[[ es comentario tambien a mitad de
    palabra en CMake real (T3, cmake -P)."""
    j = i
    if src[j] == "#":
        # (Ronda 31, A5-R31-02.) La rama # NO se condiciona al caracter
        # previo: un #[[ es un comentario con corchetes en CMake real
        # aunque la # vaya a mitad de palabra (`foo#[[bar]]` se vacia
        # entero, verificado con cmake -P). Lo que si se condiciona es
        # la rama [ de abajo.
        j += 1
    elif src[j] == "[":
        # (Ronda 31, A5-R31-02.) Un [[ solo abre un argumento con
        # corchetes si empieza un argumento: inicio de fichero, blanco
        # o `(`. A mitad de palabra (`a[[b]]`), tras `;` (S1: valor
        # literal `a;[[b]]`), tras `,` o `}` (S3/S4: literal) o tras
        # `"` (T2: error de sintaxis en CMake real) NO es un bracket:
        # es texto literal y el vaciado se tragaba el codigo siguiente
        # hasta el ]] (fail-open verificado: un `(` dentro pasaba la
        # puerta en verde, S5b). Con la puerta, los corchetes del texto
        # literal se cuentan y se equilibran solos ([[b]] abre y
        # cierra), y el `(` que escondia sale a la luz. La rama # de
        # arriba queda como estaba: #[[ SI es comentario tambien a
        # mitad de palabra (T3, cmake -P).
        if not (j == 0 or src[j - 1] in " \t\n\r("):
            return None
    else:
        return None
    if j >= len(src) or src[j] != "[":
        return None
    j += 1
    eq = 0
    while j < len(src) and src[j] == "=":
        eq += 1
        j += 1
    if j >= len(src) or src[j] != "[":
        return None
    term = "]" + "=" * eq + "]"
    k = src.find(term, j + 1)
    if k < 0:
        return None
    return k + len(term)


def _is_cmake_template(path):
    """True si path es una plantilla CMake `*.*.cmake`.

    (Ronda 31, A5-R31-01.) Un fichero `Foo.java.cmake` / `Foo.h.cmake`
    / `Foo.xml.cmake` NO es CMake: es una plantilla `configure_file`
    del lenguaje destino con sustituciones @VAR@. Un `Foo.cmake` a
    secas (un solo punto) si es un modulo CMake. El `if` de una
    plantilla Java es Java, no un bloque CMake: check_cmake_blocks lo
    marcaba como `if sin cerrar` (3 FPs vivos: SDLEntryTestActivity
    .java.cmake:34/:56, SDLTestActivity.java.cmake:14)."""
    base = os.path.basename(path)
    return base.endswith(".cmake") and base.count(".") >= 2


def _cmake_template_lang(path):
    """Lenguaje destino de una plantilla CMake, o None.

    (Ronda 31, A5-R31-01.) `*.java.cmake` se escanea como Java y
    `*.h/*.c/*.cpp.cmake` como C++: con el modo CMake, los comentarios
    `//` y `/* */` del lenguaje destino no se vaciaban y un `(` dentro
    de un comentario contaba como codigo (en SDL_build_config.h.cmake
    hay 40+ comentarios `/* */`; hoy pasa por suerte, sin parentesis
    desequilibrados dentro). `*.xml.cmake` y otras extensiones no
    conocidas devuelven None y conservan el modo CMake (solo se les
    salta el balance de bloques, que tampoco es CMake)."""
    base = os.path.basename(path)
    if not _is_cmake_template(path):
        return None
    mid = base[:-len(".cmake")].rsplit(".", 1)[-1].lower()
    if mid == "java":
        return "java"
    if mid in ("h", "c", "cpp", "cc", "cxx", "hpp", "hh", "hxx"):
        return "cpp"
    return None


def _strip_flags(path):
    """(is_cmake, is_python, is_kotlin, is_shell, is_java) para path.

    (Ronda 31, A5-R31-01.) Un solo sitio calcula los flags: antes
    check_brackets y check_file los derivaban por separado del nombre
    (dos copias que podian divergir) y las plantillas `*.*.cmake`
    caian en modo CMake en ambas. Las plantillas con lenguaje destino
    conocido usan ese lenguaje; el resto conserva la regla vieja."""
    tmpl = _cmake_template_lang(path)
    if tmpl == "java":
        return (False, False, False, False, True)
    if tmpl == "cpp":
        return (False, False, False, False, False)
    return (
        path.endswith("CMakeLists.txt") or path.endswith(".cmake"),
        path.endswith(".py"),
        path.endswith((".kt", ".kts", ".gradle")),
        path.endswith(".sh"),
        path.endswith(".java"),
    )


def _strip_code(src, is_cmake=False, is_python=False, is_kotlin=False,
                is_shell=False, is_java=False):
    """Quita comentarios y contenido de strings/chars (los deja como
    espacios, conservando saltos de linea) para que el conteo de
    corchetes no se confunda con `"` o `}` dentro de un regex, un
    texto o un comentario (eso era lo que enganaba al chequeo viejo
    en TtmlParser).
    is_cmake: en CMakeLists.txt/.cmake el comentario es `#` hasta fin
    de linea y NO existen strings con comilla simple (un apostrofe en
    un comentario, p. ej. `# the port's main.cpp`, abria un string que
    nunca cerraba: falso positivo cazado por el coordinador M1, 2026-11-13).
    is_python: en `.py` el comentario tambien es `#` hasta fin de linea
    (un apostrofe en un comentario, p. ej. `# parent's`, abria un string
    fantasma que se tragaba el resto del archivo, y un `(` sin cerrar en
    un comentario contaba como corchete abierto: 3 falsos positivos en
    el HEAD remoto de localize_fix_col.py, caza ronda 3, 2026-11-13).
    La rama `#` va antes de la de comilla simple para que un apostrofe
    dentro del comentario no abra un string.
    is_kotlin: solo en .kt/.kts/.gradle se tratan las plantillas
    ${...} como codigo (ronda 25, A5-R25-09): en .py/.cpp/.sh un
    "${...}" es texto y el escaneo de plantillas se tragaba el resto
    del fichero buscando el `}` de cierre (la puerta nueva se marcaba
    a si misma con 8 problemas por el body.find("${{", i) del chequeo
    de expresiones de GitHub Actions).
    is_shell: en `.sh` el comentario es `#` hasta fin de linea, pero
    SOLO si # abre palabra (ronda 26, A5-R26-05; manual de bash 3.1.3:
    la palabra empieza a inicio de linea, tras blanco sin entrecomillar
    o tras un operador). Un # a mitad de palabra (foo#bar, ${x#y}, $#,
    VAR=#foo) es literal y NO abre comentario (verificado en bash 5.2:
    `!#foo` intenta ejecutar el comando `!#foo`, no es comentario).
    Y en shell NO existen comentarios `//` ni `/* */` (el manual: bash
    no tiene sintaxis de comentario de bloque): un `//` es division
    de Python en un heredoc o `http://` en una URL, y un `/*` es un
    glob — tratarlos como comentario se tragaba codigo (en los .sh de
    wivi514-casezero, un `//` de division en un heredoc Python se
    comia los `)` de cierre y un `(` de comentario dejaba un duplicado
    `BIAS =` fantasma). Por eso las ramas `//` y `/* */` se apagan
    con is_shell.
    is_cmake: en CMake TAMPOCO existen `//` ni `/* */` (solo `#` y
    `#[[...]]`): un `/*` es un glob de ficheros (`/asm/*.s`,
    `/*.c`) y un `//` es una URL sin entrecomillar
    (`GIT_REPOSITORY https://...`). La rama vieja trataba el `/*`
    del glob como un comentario de bloque y se tragaba el resto del
    fichero hasta el siguiente `*/` (en vivo: tests/ppc/CMakeLists
    :16 se tragaba 94 lineas, blosc :96, capstone :584, lzfse :127;
    y el `//` de las URLs se tragaba el `)` de cierre en cli11).
    Por eso las ramas `//` y `/* */` se apagan tambien con is_cmake.
    """
    out = []
    i = 0
    n = len(src)
    while i < n:
        c = src[i]
        two = src[i:i + 2]
        three = src[i:i + 3]
        if is_cmake:
            # (Ronda 30, A5-R30-09.) Argumentos/comentarios con
            # corchetes: se vacian enteros (conservando saltos de
            # linea) antes que cualquier otra rama, para que ni la "
            # ni la # de dentro se interpreten. Va primero porque un
            # [[ dentro de un string o de un comentario # ya lo
            # consume su rama, y un # de un #[[ no es comentario de
            # linea (la rama # solo vaciaria la primera linea).
            _br = _cmake_bracket_end(src, i)
            if _br is not None:
                for _k in range(i, _br):
                    out.append("\n" if src[_k] == "\n" else " ")
                i = _br
                continue
        if two == "//" and not is_shell and not is_cmake:
            # (Ronda 32, A5-R32-04.) Fase 2 de C++ (line splicing): una
            # `//` terminada en `\` continua el comentario en la linea
            # siguiente (la `\` + salto se borran antes de nada). La
            # rama vieja cortaba en el primer `\n` y el texto de la
            # linea siguiente contaba como codigo: un `(` o `{` sin
            # cerrar ahi daba un falso positivo de corchetes (y en
            # crosscheck, una llamada o definicion fantasma). Solo en
            # C++: en Kotlin/Java no hay splicing (la `\` final es
            # solo un caracter del comentario) y en Python la `//` es
            # division, asi que con is_kotlin/is_java/is_python la
            # rama sigue cortando en el primer salto. El salto
            # consumido se conserva como `\n` para no mover las
            # lineas.
            while True:
                while i < n and src[i] != "\n":
                    out.append(" ")
                    i += 1
                if (i < n and i > 0 and src[i - 1] == "\\"
                        and not is_kotlin and not is_java
                        and not is_python):
                    out.append("\n")
                    i += 1
                    continue
                break
        elif two == "/*" and not is_shell and not is_cmake:
            out.append(" ")
            out.append(" ")
            i += 2
            while i < n and src[i:i + 2] != "*/":
                out.append("\n" if src[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append(" ")
                out.append(" ")
                i += 2
        elif is_python and c == "#":
            # Comentario Python: hasta fin de linea. Va antes de la rama
            # de comilla simple para que un apostrofe dentro del
            # comentario no abra un string.
            while i < n and src[i] != "\n":
                out.append(" ")
                i += 1
        elif is_cmake and c == "#" and (
                i == 0 or src[i - 1] in " \t\n\r();\"}]>" ):
            # (Ronda 30, A5-R30-08.) Comentario CMake: hasta fin de
            # linea, pero SOLO si el # abre un argumento (inicio de
            # linea, blanco, (, ), ;, ", }, ] o >). A mitad de
            # argumento el # es texto: \\#1394 es un argumento
            # literal (la # va pegada a \\, sin blanco) y la rama
            # vieja, que trataba CUALQUIER # como comentario, se
            # tragaba el ) de cierre (4 FPs vivos en
            # catch2/tests/CMakeLists :313/:315/:358/:362). En Python
            # el # es comentario siempre (rama de arriba); en CMake
            # no (misma idea que la guarda de palabra de shell,
            # A5-R26-05, con el conjunto de CMake).
            while i < n and src[i] != "\n":
                out.append(" ")
                i += 1
        elif is_shell and c == "#" and (i == 0 or src[i - 1] in " \t\n;|&()<>"):
            # (Ronda 26, A5-R26-05.) Comentario shell: hasta fin de linea,
            # solo si # abre palabra (inicio de linea, blanco sin
            # entrecomillar, u operador ; | & ( ) < >). Va antes de la rama
            # de comilla simple, igual que la de CMake/Python: un apostrofe
            # dentro del comentario no abre un string. Un # a mitad de
            # palabra (foo#bar, ${x#y}, $#, VAR=#foo, !#foo) es literal.
            while i < n and src[i] != "\n":
                out.append(" ")
                i += 1
        elif three == '"""' and (is_python or is_kotlin or is_java):
            # (Ronda 30, A5-R30-03.) Solo Python (string triple), Kotlin
            # (raw string) y Java (text block, desde Java 15) tienen
            # strings """. En C++/shell/CMake NO existen: ahi """ son
            # dos literales adyacentes ("" + "...") y la rama vieja, sin
            # guarda, se tragaba el resto del fichero buscando el
            # siguiente """ (verificado en sintetico: un { sin cerrar
            # tras una linea """ pasaba la puerta en verde, fail-open).
            # Sin ocurrencias en el arbol real (grep 0 en .cpp/.h/.sh),
            # asi que la regresion no cambia; la guarda cierra el
            # agujero para el proximo fichero que traiga """.
            _fstr = is_python and _is_fstring_prefix(src, i)
            out.append("   ")
            i += 3
            while i < n:
                if src[i:i + 3] == '"""':
                    # Una comilla de contenido justo antes del cierre
                    # se escribe """" (4 comillas): la primera es
                    # contenido y las tres siguientes cierran. Si la
                    # cuarta tambien es comilla, la primera es
                    # contenido y se sigue buscando el cierre.
                    if i + 3 < n and src[i + 3] == '"':
                        out.append(" ")
                        i += 1
                        continue
                    break
                elif is_kotlin and src[i] == "$" and i + 1 < n and src[i + 1] == "{":
                    # (Ronda 28, A5-R28-03.) Interpolacion ${...} en un
                    # raw string Kotlin: su contenido es codigo, no
                    # texto (antes se vaciaba entero y un corchete sin
                    # cerrar dentro pasaba la puerta en verde).
                    i = _copy_template(src, i, out, dollar=True)
                    continue
                elif _fstr and src[i] == "{":
                    # (Ronda 28, A5-R28-03.) Interpolacion {...} en un
                    # f-string triple: su contenido es codigo. '{{' es
                    # una llave literal y se vacia como texto.
                    if i + 1 < n and src[i + 1] == "{":
                        out.append(" ")
                        out.append(" ")
                        i += 2
                        continue
                    i = _copy_template(src, i, out, dollar=False)
                    continue
                out.append("\n" if src[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append("   ")
                i += 3
        elif is_python and three == "'''":
            # (Ronda 24, A5-R24-05.) Triple-simple igual que triple-doble:
            # sin esta rama, un apostrofe dentro de un string '''...'''
            # (p. ej. '''don't (x''') rompia el pairing de comillas y el
            # `(` del texto se contaba como codigo (falso positivo
            # "corchete sin cerrar"). Simetrico a la rama """ de arriba,
            # incluido el caso de 4 comillas seguidas ('''' -> la primera
            # es contenido). Solo Python: en Kotlin/C++ ''' no existe.
            _fstr = _is_fstring_prefix(src, i)
            out.append("   ")
            i += 3
            while i < n:
                if src[i:i + 3] == "'''":
                    if i + 3 < n and src[i + 3] == "'":
                        out.append(" ")
                        i += 1
                        continue
                    break
                elif _fstr and src[i] == "{":
                    # (Ronda 28, A5-R28-03.) Interpolacion {...} en un
                    # f-string triple-simple: su contenido es codigo.
                    if i + 1 < n and src[i + 1] == "{":
                        out.append(" ")
                        out.append(" ")
                        i += 2
                        continue
                    i = _copy_template(src, i, out, dollar=False)
                    continue
                out.append("\n" if src[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append("   ")
                i += 3
        elif c == '"':
            # (Ronda 30, A5-R30-08.) En CMake una comilla precedida
            # por un numero IMPAR de contrabarras es una comilla
            # escapada (texto literal), no el inicio de un string:
            # el \" de vulkan-loader/CMakeLists :356 y de
            # FindLcov.cmake :345 (que abre un string fantasma que se
            # traga el ) de :353 y el endif() de :354) abria un string
            # fantasma que se tragaba el )) de cierre (y en FindLcov
            # el endif). Con numero PAR (\\") la comilla SI abre
            # string (la \\ es una contrabarra literal). Solo CMake:
            # en C++/Python/Kotlin/shell una " fuera de string no
            # lleva contrabarra delante en codigo valido (ahi la \ es
            # continuacion de linea, y la " de la linea siguiente SI
            # abre string).
            if is_cmake:
                _bs = 0
                _b = i - 1
                while _b >= 0 and src[_b] == "\\":
                    _bs += 1
                    _b -= 1
                if _bs % 2 == 1:
                    out.append(c)
                    i += 1
                    continue
            # (Hunt v1.4.6, ronda 29, A5-R29-05.) Raw string C++: R"delim(
            # ...)delim" — su contenido es TEXTO y puede traer comillas
            # dobles (p. ej. el regex de project_scan.cpp:90,
            # R"(^\\s*#\\s*include\\s*[<"]([^>"]+)[>"])"). La rama vieja
            # trataba la primera comilla interior como el cierre del
            # string y el resto se desincronizaba (falso positivo
            # "corchete sin pareja: ]" en :90, en vivo). Solo C/C++:
            # en Python/Kotlin/shell/CMake R"..." no es un raw string
            # (o no existe) y la rama normal ya lo trata bien. Misma
            # deteccion que crosscheck_static.strip (ronda 25): prefijo
            # u8/u/U/L/R sin identificador pegado delante, delimitador
            # de hasta 16 caracteres sin espacio ni ()\\, y cierre
            # )delim". Sin cierre, se sigue como antes.
            if not is_python and not is_kotlin and not is_shell and not is_cmake:
                _pre = src[max(0, i - 4):i]
                _m = re.search(r"(?<![A-Za-z0-9_])(u8R|uR|UR|LR|R)$", _pre)
                if _m:
                    _dstart = i + 1
                    _dend = src.find("(", _dstart, _dstart + 17)
                    _delim = src[_dstart:_dend] if _dend > 0 else None
                    if (_delim is not None
                            and all(ch not in " ()\\" for ch in _delim)):
                        _term = ")" + _delim + '"'
                        _tend = src.find(_term, _dend + 1)
                        if _tend >= 0:
                            for _t in range(len(_m.group(1))):
                                out[len(out) - 1 - _t] = " "
                            for _k in range(i, _tend + len(_term)):
                                out.append("\n" if src[_k] == "\n" else " ")
                            i = _tend + len(_term)
                            continue
            _fstr = is_python and _is_fstring_prefix(src, i)
            out.append(" ")
            i += 1
            while i < n and src[i] != '"':
                if src[i] == "\\":
                    out.append(" ")
                    i += 1
                    if i < n:
                        out.append(" " if src[i] != "\n" else "\n")
                        i += 1
                elif is_shell and src[i] == "$" and i + 1 < n and src[i + 1] in ("(", "{"):
                    # (Ronda 28, A5-R28-06.) Sustitucion $(...) o ${...}
                    # dentro de comillas dobles: su contenido es CODIGO
                    # y puede traer comillas dobles anidadas (p. ej.
                    # "$(echo "a]")" o el sed de la :555 del FULL).
                    # Si se tratara como texto, la comilla anidada
                    # cerraria el string exterior y el resto de la
                    # linea se contaria como codigo (falso positivo
                    # "corchete sin pareja"). Se busca el cierre
                    # respetando comillas y se vacia el contenido como
                    # codigo shell (con sus strings anidados vaciados
                    # por recursion); sin cierre, se sigue como antes.
                    closer = ")" if src[i + 1] == "(" else "}"
                    end = _shell_subst_end(src, i + 2, closer)
                    if end < 0:
                        out.append(" ")
                        i += 1
                        continue
                    out.append("$")
                    out.append(src[i + 1])
                    out.append(_strip_code(src[i + 2:end - 1],
                                           is_shell=True))
                    out.append(closer)
                    i = end
                    continue
                elif is_kotlin and src[i] == "$" and i + 1 < n and src[i + 1] == "{":
                    # (Ronda 25, A5-R25-09.) Solo Kotlin: en .py/.cpp/.sh
                    # "${...}" no es una plantilla y el escaneo de la
                    # plantilla se tragaba el resto del fichero buscando
                    # el `}` de cierre (la puerta nueva se marcaba a si
                    # misma con 8 problemas por el body.find("${{", i)
                    # del chequeo de expresiones de GitHub Actions).
                    # Plantilla Kotlin ${...}: su contenido es CODIGO, no
                    # texto (puede traer strings anidados con comillas,
                    # p. ej. "${x.replace("\"", "\\\"")}" en
                    # build.gradle.kts:34). Si se tratara como texto, la
                    # comilla de cierre del string anidado cerraria el
                    # string exterior y el resto de la linea se contaria
                    # como codigo (falso positivo "corchete sin pareja",
                    # caza v1.4.2 ronda 2, 2026-11-13). Se copia el codigo
                    # tal cual (los corchetes de dentro cuentan) y se
                    # vacian los strings anidados (_copy_template).
                    i = _copy_template(src, i, out, dollar=True)
                    continue
                elif _fstr and src[i] == "{":
                    # (Ronda 28, A5-R28-03.) Interpolacion {...} de un
                    # f-string de Python: su contenido es codigo, no
                    # texto (antes se vaciaba y un corchete sin cerrar
                    # dentro pasaba la puerta en verde). '{{' es una
                    # llave literal y se vacia como texto.
                    if i + 1 < n and src[i + 1] == "{":
                        out.append(" ")
                        out.append(" ")
                        i += 2
                        continue
                    i = _copy_template(src, i, out, dollar=False)
                    continue
                else:
                    out.append("\n" if src[i] == "\n" else " ")
                    i += 1
            if i < n:
                out.append(" ")
                i += 1
        elif c == "'" and not is_cmake:
            # (Ronda 30, A5-R30-04.) Separador de digitos de C++14
            # (10'000'000, 0xFFFF'FFFF): un ' entre dos digitos
            # hexadecimales NO abre un char. Misma idea que
            # crosscheck_static.strip (ronda 25, A5-R25-06), pero ahi
            # solo decimal y aqui tambien hex: la F de 0xFFFF'FFFF no
            # es .isdigit(). Solo C/C++ (los demas flags apagados):
            # en shell 1'000' es comilla y en Python/Kotlin/Java el
            # ' no es separador. Sin esto, el ' abria un char
            # fantasma que se tragaba codigo hasta el siguiente ' del
            # fichero (la rama no paraba en fin de linea): en vivo,
            # achievement_manager :29-30 se tragaba 277 lineas y
            # xam_user :955 se tragaba hasta el ' de game's en :963
            # (4 FPs de corchetes en total). Y un char sin cerrar
            # solo se vacia hasta fin de linea (como crosscheck):
            # nunca se traga el resto del fichero. En shell no se
            # aplica la parada (una comilla simple SI puede abarcar
            # varias lineas); la parada solo cubre C++/Python/Kotlin.
            _is_cpp = not (is_cmake or is_python or is_kotlin
                           or is_shell or is_java)
            if (_is_cpp and i > 0 and i + 1 < n
                    and src[i - 1] in "0123456789abcdefABCDEF"
                    and src[i + 1] in "0123456789abcdefABCDEF"):
                out.append(c)
                i += 1
                continue
            out.append(" ")
            i += 1
            while i < n and src[i] != "'" and (is_shell or src[i] != "\n"):
                if src[i] == "\\":
                    out.append(" ")
                    i += 1
                    if i < n:
                        out.append(" " if src[i] != "\n" else "\n")
                        i += 1
                else:
                    out.append("\n" if src[i] == "\n" else " ")
                    i += 1
            if i < n and src[i] == "'":
                out.append(" ")
                i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _copy_template(src, i, out, dollar):
    """Copia una interpolacion como codigo y vacia sus strings anidados.

    (Ronda 28, A5-R28-03.) `dollar` True: la interpolacion empieza en
    '${' (Kotlin); False: empieza en '{' (f-string de Python). Los
    corchetes de dentro cuentan (antes se vaciaban como texto y un
    corchete sin cerrar dentro pasaba la puerta en verde) y los strings
    anidados se vacian para que sus comillas no cierren el string
    exterior. Devuelve el indice tras el '}' de cierre (o len(src) si
    no hay cierre). Longitud preservada: lo copiado ocupa lo mismo que
    el fuente, asi que los numeros de linea no se mueven."""
    n = len(src)
    if dollar:
        out.append("$")
        out.append("{")
        i += 2
    else:
        out.append("{")
        i += 1
    depth = 1
    while i < n and depth > 0:
        ch = src[i]
        if ch == '"' or ch == "'":
            q = ch
            out.append(" ")
            i += 1
            while i < n and src[i] != q:
                if src[i] == "\\" and i + 1 < n:
                    out.append(" ")
                    out.append(" " if src[i + 1] != "\n" else "\n")
                    i += 2
                else:
                    out.append("\n" if src[i] == "\n" else " ")
                    i += 1
            if i < n:
                out.append(" ")
                i += 1
        elif ch == "{":
            depth += 1
            out.append(ch)
            i += 1
        elif ch == "}":
            depth -= 1
            out.append(ch)
            i += 1
        else:
            out.append(ch)
            i += 1
    return i


def _is_fstring_prefix(src, i):
    """True si la comilla en src[i] abre un f-string de Python: justo
    antes hay un prefijo [rRbBuUfF]* con 'f'/'F' y sin identificador
    pegado delante (p. ej. f"...", rf"...", fr'''...'''; no xf"...")."""
    j = i - 1
    seen_f = False
    while j >= 0 and src[j] in "fFrRbBuU":
        if src[j] in "fF":
            seen_f = True
        j -= 1
    if not seen_f:
        return False
    return j < 0 or not (src[j].isalnum() or src[j] == "_")


def check_guard_string_escapes(src, path, problems):
    """Contrabarras literales en strings que alimentan codigo generado.

    (Ronda 25, A5-R25-02; leccion del run #46 rojo, bug B2.) El snippet
    custom B2 de la guardia R24 se escribio con los escapes de salto de
    linea y tabulador duplicados en el .py, asi que el .cpp generado
    llevaba secuencias contrabarra+n en vez de saltos de linea y el
    bloque entero colapso en una sola linea fisica
    (childoflight_recomp.63.cpp:9703 "expected expression"). La guardia
    ya lleva su propio fail-closed en guard_file (ninguna linea GUARD_
    con contrabarra), pero check_push.py -- la puerta que corre ANTES
    de pushear -- no lo cazaba: un .py con ese error pasaba en verde.
    Invariante (la misma que guard_file): los snippets de guardia nunca
    contienen contrabarras. Se revisa el VALOR de cada literal string
    (tokenize + literal_eval, sin ejecutar nada): si menciona GUARD_ y
    contiene una contrabarra, es el bug B2. Solo strings con GUARD_:
    un escape legitimo (p. ej. un replace de contrabarras o el propio
    chequeo de guard_file) no menciona GUARD_ y no se marca. Los
    f-strings se revisan por su parte literal (Python 3.12+): un grupo
    de f-strings yuxtapuestos se evalua como un solo valor (igual que
    los strings normales, R28-04), y una contrabarra en el valor se
    detecta tambien con escape simple invalido (una sola contrabarra
    seguida de una letra que no inicia un escape valido) y en
    f-strings raw (`rf"..."`), donde cualquier contrabarra es literal
    (ronda 32, A5-R32-03)."""
    import ast
    import io
    import tokenize
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(src).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return
    fstring_middle = getattr(tokenize, "FSTRING_MIDDLE", None)
    fstring_start = getattr(tokenize, "FSTRING_START", None)
    fstring_end = getattr(tokenize, "FSTRING_END", None)
    _src_lines = src.split("\n")

    def _fstring_has_bs(tok, raw):
        # ¿La parte literal `tok` deja una contrabarra en el VALOR?
        # Raw (`rf"..."`): cualquier contrabarra es literal. Normal:
        # una contrabarra DOBLE deja una contrabarra, y una contrabarra
        # SIMPLE seguida de un caracter que no inicia un escape valido
        # (`\\d`, `\\{`, `\ `, ...) es un escape invalido que Python
        # conserva tal cual (con SyntaxWarning). No marcan: `\n \t \r
        # \\ \' \" \a \b \f \v`, octal, `\x \u \U \N` ni la continuacion
        # de linea (`\` + salto). Una contrabarra SUELTA al final de la
        # parte literal se resuelve con el caracter que viene despues en
        # el fuente: `{` (empieza una expresion, `\{` invalido) marca;
        # la comilla de cierre (`\"`) no.
        text = tok.string
        if raw:
            return "\\" in text
        probe = text
        row, col = tok.end
        if 1 <= row <= len(_src_lines) and col < len(_src_lines[row - 1]):
            probe = text + _src_lines[row - 1][col]
        return re.search(r"\\(?:\\|[^nrt\\'\"abfv0-7xuUN\n])", probe) is not None

    def _fstring_group(i):
        # Evaluar el grupo de literales f-string consecutivos que
        # empieza en el FSTRING_START de tokens[i] (el primero del
        # grupo; el llamador ya descarto los que continuan un grupo).
        # Devuelve (has_guard, has_bs, first_line). Las partes
        # literales se toman por MIDDLE (nunca se unen a traves de una
        # expresion `{...}`: su valor interviene y un GUARD_ partido
        # por ella no es un GUARD_ en el valor); solo se une el final
        # de un literal con el principio del siguiente (yuxtaposicion,
        # el valor SI se concatena ahi). Los tokens dentro de las
        # expresiones se LEEN pero no se consumen: el bucle principal
        # los visita despues (un string normal anidado en una
        # expresion sigue revisandose por su propia rama).
        literals = []
        cur = []
        raw = False
        first_line = tokens[i].start[0]
        depth = 0
        j = i
        while j < n_tok:
            t = tokens[j]
            if t.type == fstring_start:
                depth += 1
                if depth == 1:
                    cur = []
                    prefix = t.string.split("'", 1)[0].split('"', 1)[0]
                    raw = "r" in prefix.lower()
            elif t.type == fstring_middle:
                if depth == 1:
                    cur.append((t, raw))
            elif t.type == fstring_end:
                depth -= 1
                if depth == 0:
                    literals.append(cur)
                    k = j + 1
                    while k < n_tok and tokens[k].type in _SKIP:
                        k += 1
                    if k < n_tok and tokens[k].type == fstring_start:
                        j = k
                        continue
                    break
            j += 1
        has_bs = any(
            _fstring_has_bs(tok, r) for lit in literals for tok, r in lit
        )
        has_guard = any("GUARD_" in tok.string for lit in literals
                        for tok, _r in lit)
        for a, b in zip(literals, literals[1:]):
            if a and b and "GUARD_" in a[-1][0].string + b[0][0].string:
                has_guard = True
        return has_guard, has_bs, first_line
    # (Ronda 28, A5-R28-04.) Los literales se agrupan por concatenacion:
    # "GUARD_..." + "foo\\nbar" y "GUARD_..." "foo\\nbar" (implicita,
    # incluso entre parentesis y a traves de varias lineas) forman UN
    # solo valor en Python, y el escape doble vive en el segundo trozo
    # mientras GUARD_ vive en el primero: mirar cada literal por
    # separado no lo cazaba (el bug B2 del run #46, misma clase). Solo
    # se agrupan literales unidos por `+` o por yuxtaposicion dentro de
    # la misma expresion (saltando solo NL y comentarios): un NEWLINE
    # corta el grupo, asi que dos sentencias seguidas con un string
    # cada una nunca se suman (eso seria un falso positivo). Un
    # literal que no se puede evaluar (p. ej. una variable tras el `+`)
    # corta el grupo sin marcar nada: no se inventa su valor.
    _SKIP = (tokenize.NL, tokenize.COMMENT)
    i = 0
    n_tok = len(tokens)
    while i < n_tok:
        tok = tokens[i]
        if tok.type == tokenize.STRING:
            vals = []
            ok_group = True
            j = i
            while True:
                t = tokens[j]
                if t.type != tokenize.STRING:
                    ok_group = False
                    break
                try:
                    v = ast.literal_eval(t.string)
                except Exception:
                    ok_group = False
                    break
                if isinstance(v, bytes):
                    v = v.decode("latin-1")
                if not isinstance(v, str):
                    ok_group = False
                    break
                vals.append(v)
                k = j + 1
                while k < n_tok and tokens[k].type in _SKIP:
                    k += 1
                if k < n_tok and tokens[k].type == tokenize.OP \
                        and tokens[k].string == "+":
                    k2 = k + 1
                    while k2 < n_tok and tokens[k2].type in _SKIP:
                        k2 += 1
                    if k2 < n_tok and tokens[k2].type == tokenize.STRING:
                        j = k2
                        continue
                if k < n_tok and tokens[k].type == tokenize.STRING:
                    j = k
                    continue
                break
            if ok_group and vals:
                val = "".join(vals)
                if "GUARD_" in val and "\\" in val:
                    problems.append(
                        f"{path}: linea {tok.start[0]}: string con GUARD_ y "
                        f"contrabarra literal (escape doble: el codigo generado "
                        f"colapsaria en una sola linea, como el bug B2 del run #46)"
                    )
            i = j + 1
            continue
        elif fstring_start is not None and tok.type == fstring_start:
            # (Ronda 32, A5-R32-03.) La rama vieja solo miraba cada
            # FSTRING_MIDDLE por separado y solo con doble contrabarra:
            # un escape simple invalido (`f"GUARD_ \d"`, una sola
            # contrabarra) pasaba en verde mientras el mismo texto en
            # un string normal se marcaba, un f-string raw (`rf"GUARD_
            # \n"`) tambien pasaba, y dos f-strings yuxtapuestos
            # (`f"GUARD_" f" \d"`) no se agrupaban como los strings
            # normales (R28-04). Ahora el grupo se evalua una sola vez
            # en su primer literal: si el literal anterior inmediato
            # es un FSTRING_END, este continua un grupo ya evaluado y
            # se salta (sin duplicar el aviso). Limitacion conocida:
            # un grupo MIXTO (f-string + string normal unidos por `+`
            # o yuxtaposicion) no se evalua como un solo valor; cada
            # lado se revisa por separado. No hay ningun caso vivo (0
            # f-strings con GUARD_ en el arbol) y la guardia real
            # construye sus snippets con strings normales.
            k = i - 1
            while k >= 0 and tokens[k].type in _SKIP:
                k -= 1
            if not (k >= 0 and tokens[k].type == fstring_end):
                has_guard, has_bs, first_line = _fstring_group(i)
                if has_guard and has_bs:
                    problems.append(
                        f"{path}: linea {first_line}: f-string con GUARD_ y "
                        f"contrabarra literal (escape doble o invalido: el "
                        f"codigo generado colapsaria en una sola linea, "
                        f"como el bug B2 del run #46)"
                    )
        i += 1


def check_python_syntax(src, path, problems):
    """Sintaxis Python real (compile(), sin ejecutar nada): el conteo de
    corchetes de arriba caza un parentesis sin cerrar, pero NO un error
    de indentacion, un `def` mal escrito o un `:` que falta -- y la
    guardia (tools/guard_r15_col.py, 1331 lineas) solo se ejecuta en CI
    DESPUES del codegen (~19 min), asi que un desliz de sintaxis
    quemaba un run entero antes de delatarse. compile() caza
    SyntaxError, IndentationError y TabError con su linea exacta.
    Devuelve False si hay error (el resto de chequeos opera sobre
    codigo roto y solo anadiria ruido)."""
    try:
        compile(src, path, "exec")
    except (SyntaxError, ValueError) as e:
        lineno = getattr(e, "lineno", None) or "?"
        problems.append(
            f"{path}: linea {lineno}: error de sintaxis Python: {e.msg} "
            f"(la guardia solo se ejecuta en CI tras el codegen)"
        )
        return False
    return True


def check_python_heredocs(src, path, problems):
    """Sintaxis Python real de los heredocs `python3 - ... <<'EOF'`.

    (Ronda 25, A5-R25-05.) bash -n no mira dentro de los heredocs: un
    error de sintaxis Python en un bloque `python3 - ... <<'EOF'` del
    script FULL pasaba bash -n y pasaba esta puerta, y solo se delataba
    en mitad del build (tras ~20 min de Gradle) -- la misma clase que
    A5-R22-01 (la guardia .py solo se ejecuta en CI tras el codegen) y
    A5-R23-03 (el .sh roto solo se delata al ejecutarlo). Solo se
    revisan los heredocs alimentados a python3 (la linea trae `python3`
    y `<<'DELIM'` o `<<"DELIM"`); un heredoc de texto (p. ej. `cat >
    README <<EOF2`) no es Python y no se toca, y un heredoc sin
    comillas (`<<EOF`, con expansion del shell) tampoco: su contenido
    no es Python puro y compilarlo daria falsos positivos. El
    delimitador se busca como linea exacta (con `<<-` se acepta
    sangria con tabs). compile() sin ejecutar nada, como
    check_python_syntax. (Ronda 28, A5-R28-05: el delimitador puede
    llevar guion o punto, p. ej. `<<'PY-EOF'`; el regex viejo solo
    aceptaba [A-Za-z0-9_] y ese heredoc no se revisaba.)"""
    lines = src.split("\n")
    n = len(lines)
    i = 0
    while i < n:
        m = re.search(r"python3\b.*<<-?\s*['\"]([A-Za-z0-9_][A-Za-z0-9_.-]*)['\"]",
                      lines[i])
        if not m:
            i += 1
            continue
        delim = m.group(1)
        dash = "<<-" in lines[i]
        j = i + 1
        body = []
        while j < n:
            line = lines[j]
            term = line.lstrip("\t") if dash else line
            if term == delim:
                break
            body.append(line)
            j += 1
        if j >= n:
            # Heredoc sin cierre: bash -n ya lo caza (el .sh no pasa
            # check_shell_syntax y este chequeo ni se corre).
            return
        try:
            compile("\n".join(body),
                    "%s:heredoc:%d" % (path, i + 2), "exec")
        except (SyntaxError, ValueError) as e:
            lineno = getattr(e, "lineno", None) or "?"
            problems.append(
                "%s: linea %d: error de sintaxis Python en heredoc "
                "(python3 <<'%s'): %s"
                % (path, i + 1 + int(lineno), delim, e.msg)
            )
        i = j + 1


def check_shell_syntax(path, problems):
    """Sintaxis shell real (bash -n, sin ejecutar nada): el conteo de
    corchetes caza un parentesis sin cerrar, pero NO un `if` sin `fi`,
    un `for` sin `done` o un `case` sin `esac` -- y un .sh roto solo se
    delata al ejecutarlo, a mitad de un build FULL (ronda 23,
    A5-R23-03). bash -n solo parsea, nunca ejecuta. Si no hay bash en
    la VM, se salta el chequeo (no es un fallo del fichero).
    Devuelve False si hay error (el resto de chequeos opera sobre
    codigo roto y solo anadiria ruido)."""
    import subprocess
    try:
        r = subprocess.run(["bash", "-n", path], capture_output=True,
                           text=True, timeout=30)
    except FileNotFoundError:
        return True
    except subprocess.TimeoutExpired:
        # (Ronda 26, A5-R26-01.) El `return True` viejo pasaba el fichero
        # en verde cuando bash -n colgaba 30 s: fail-open, misma clase
        # que A5-R25-03 (timeout en check_workflow_bash_blocks, ya
        # arreglado ahi pero no aqui). Un timeout es un fallo del
        # chequeo, no del fichero: se registra y el fichero no pasa.
        problems.append(
            f"{path}: timeout al validar la sintaxis shell "
            f"(bash -n > 30 s)"
        )
        return False
    except OSError as e:
        # (Ronda 26, A5-R26-01.) bash presente pero no ejecutable
        # (PermissionError) o similar: el viejo no lo cazaba y subia el
        # traceback sin resumen. Fail-closed con mensaje claro.
        problems.append(
            f"{path}: no se pudo ejecutar bash -n ({e})"
        )
        return False
    if r.returncode != 0:
        first = (r.stderr or "").strip().splitlines()
        problems.append(
            f"{path}: error de sintaxis shell: "
            f"{first[0] if first else 'bash -n fallo'}"
        )
        return False
    return True


def check_brackets(src, path, problems):
    is_cmake, is_python, is_kotlin, is_shell, is_java = _strip_flags(path)
    clean = _strip_code(src, is_cmake=is_cmake, is_python=is_python,
                        is_kotlin=is_kotlin, is_shell=is_shell,
                        is_java=is_java)
    stack = []
    pairs = {")": "(", "]": "[", "}": "{"}
    opens = set(pairs.values())
    for i, ch in enumerate(clean):
        if ch in opens:
            stack.append((ch, clean.count("\n", 0, i) + 1))
        elif ch in pairs:
            if not stack or stack[-1][0] != pairs[ch]:
                problems.append(f"{path}: linea {clean.count(chr(10), 0, i) + 1}: corchete sin pareja: {ch}")
                return
            stack.pop()
    for ch, line in stack:
        problems.append(f"{path}: linea {line}: corchete sin cerrar: {ch}")


# Expresiones ${{ }} de GitHub Actions dentro de un bloque run: (ronda 24,
# A5-R24-02). bash -n las rechaza como `bad substitution`; se neutralizan
# antes de parsear (la expresion se sustituye por un token, nunca se
# ejecuta nada).
GHA_EXPR_RE = re.compile(r"\$\{\{.*?\}\}", re.S)


def _neutralize_gha_exprs(body):
    """Sustituye cada expresion ${{ ... }} por un token (nunca se ejecuta).

    (Ronda 25, A5-R25-03.) El regex no-greedy de antes cortaba en el
    primer `}}`, tambien si iba DENTRO de un string de la expresion
    (p. ej. ${{ format('a}}b') }}): el resto (`b') }}`) quedaba como
    texto bash y bash -n lo marcaba como error de sintaxis -- un falso
    positivo sobre un bloque valido (la expresion es valida en GitHub).
    El escaneo sigue las comillas ('...' y "...", con la contrabarra
    como escape) y solo cierra en un `}}` fuera de comillas. Si no hay
    cierre (expresion sin cerrar o comilla sin cerrar), se usa el regex
    viejo para ese tramo: el comportamiento anterior queda como
    fallback, nunca peor."""
    out = []
    i = 0
    n = len(body)
    while True:
        j = body.find("${{", i)
        if j < 0:
            out.append(body[i:])
            break
        out.append(body[i:j])
        k = j + 3
        quote = None
        end = -1
        while k < n - 1:
            c = body[k]
            if quote is None:
                if c in ("'", '"'):
                    quote = c
                elif c == "}" and body[k + 1] == "}":
                    end = k
                    break
            else:
                if c == "\\":
                    k += 1
                elif c == quote:
                    quote = None
            k += 1
        if end < 0:
            m = GHA_EXPR_RE.match(body, j)
            if m:
                out.append("__GHA_EXPR__")
                i = m.end()
                continue
            out.append(body[j:])
            break
        out.append("__GHA_EXPR__")
        i = end + 2
    return "".join(out)


def check_workflow_bash_blocks(data, path, problems):
    """Sintaxis bash real (bash -n) de los bloques `run:` con shell bash
    de un workflow (idea retenida de R23 §5, ahora prototipada: el job 2
    del workflow corre en ubuntu-24.04 y sus 15 pasos `run:` usan el
    shell por defecto, bash; lo mismo los otros dos workflows). Un `if`
    sin `fi` en un paso del job 2 hoy solo se delata en CI tras ~30 min
    de job 1. Los pasos pwsh se saltan (no hay pwsh en esta VM) y los
    `uses:` no tienen `run:`. Las expresiones ${{ }} se neutralizan
    antes de parsear; si el bloque trae un error real DESPUES de una
    expresion, bash -n lo sigue cazando (verificado en los negativos).
    Si no hay bash en la VM, se salta el chequeo (no es un fallo del
    fichero)."""
    import subprocess
    import tempfile
    import os
    if not isinstance(data, dict):
        return
    jobs = data.get("jobs")
    if not isinstance(jobs, dict):
        return
    wf_default = ""
    _d = data.get("defaults")
    if isinstance(_d, dict) and isinstance(_d.get("run"), dict):
        wf_default = str(_d["run"].get("shell", "") or "")
    for job_name, job in jobs.items():
        if not isinstance(job, dict):
            continue
        runs_on = job.get("runs-on", "")
        if isinstance(runs_on, list):
            runs_on = " ".join(str(x) for x in runs_on)
        runs_on = str(runs_on or "")
        job_default = wf_default
        _d = job.get("defaults")
        if isinstance(_d, dict) and isinstance(_d.get("run"), dict):
            job_default = str(_d["run"].get("shell", "") or "") or wf_default
        steps = job.get("steps")
        if not isinstance(steps, list):
            continue
        for step in steps:
            if not isinstance(step, dict):
                continue
            body = step.get("run")
            if not isinstance(body, str):
                continue
            shell = str(step.get("shell", "") or "") or job_default
            if shell:
                is_bash = "bash" in shell
            else:
                # Sin shell explicito: el default depende del runner
                # (windows -> pwsh, resto -> bash).
                is_bash = "windows" not in runs_on.lower()
            if not is_bash:
                continue
            neutral = _neutralize_gha_exprs(body)
            name = step.get("name") or "<sin nombre>"
            tmp = None
            try:
                fd, tmp = tempfile.mkstemp(suffix=".sh")
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(neutral)
                r = subprocess.run(["bash", "-n", tmp], capture_output=True,
                                   text=True, timeout=30)
            except FileNotFoundError:
                # Sin bash en la VM: se salta el chequeo (precedente
                # A5-R23-03; no es un fallo del fichero).
                return
            except subprocess.TimeoutExpired:
                # (Ronda 25, A5-R25-03.) El `return` viejo abandonaba el
                # fichero entero en silencio: un bloque que colgara
                # bash -n 30 s dejaba sin revisar todos los pasos
                # siguientes y la puerta salia en verde sin haberlos
                # mirado (fail-open, misma clase que A5-R24-04 en F0).
                # Un timeout es un fallo del chequeo, no del fichero:
                # se registra y se sigue con el paso siguiente.
                problems.append(
                    f"{path}: job {job_name} paso '{name}': timeout al "
                    f"validar la sintaxis bash en run: (bash -n > 30 s)"
                )
                continue
            except OSError as e:
                # (Ronda 26, A5-R26-02.) mkstemp/fdopen/write o el propio
                # bash -n pueden fallar con OSError (p. ej. ENOSPC si /tmp
                # esta lleno — leccion 2026-11-13: /tmp al 100% por un log
                # en bucle —, o PermissionError si bash no es ejecutable):
                # el viejo no lo cazaba y subia el traceback sin resumen,
                # abortando la puerta entera sin revisar los ficheros
                # restantes. Un fallo al crear el temporal afecta a todos
                # los pasos igual, asi que se registra una vez y se
                # abandona el chequeo (en rojo, nunca en verde).
                problems.append(
                    f"{path}: no se pudo validar la sintaxis bash en run: "
                    f"({e})"
                )
                return
            finally:
                if tmp:
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass
            if r.returncode != 0:
                first = (r.stderr or "").strip().splitlines()
                problems.append(
                    f"{path}: job {job_name} paso '{name}': error de "
                    f"sintaxis bash en run: "
                    f"{first[0] if first else 'bash -n fallo'}"
                )


# Bloques CMake: apertura -> cierre (leccion run #29, 2026-11-23).
CMAKE_BLOCKS = {
    "if": "endif",
    "foreach": "endforeach",
    "while": "endwhile",
    "function": "endfunction",
    "macro": "endmacro",
    "block": "endblock",
}
CMAKE_CLOSERS = {v: k for k, v in CMAKE_BLOCKS.items()}


def check_cmake_blocks(clean, path, problems):
    """Balance de bloques CMake (if/endif, foreach/endforeach, ...).
    check_brackets solo cuenta parentesis: el commit R10 6085a84 dejo
    7 if / 6 endif (un endif() borrado por un diff) y el run #29 murio
    en configure con la puerta en verde -- los parentesis estaban
    balanceados. Se tokenizan los comandos de bloque sobre el codigo
    LIMPIO (sin strings ni comentarios, asi un `if(` dentro de un texto
    no cuenta). `else`/`elseif` solo valen dentro de un `if` abierto.
    Los comandos CMake no distinguen mayusculas/minusculas (IF/EndIf
    valen igual).
    (Ronda 32, A5-R32-02.) Un `else()`/`elseif()` tras un `else()` del
    mismo `if` es un error en CMake real ("Flow control statements are
    not properly nested") y la puerta lo pasaba en verde: el `else`
    no marcaba nada en la pila, asi que un `elseif` posterior seguia
    viendo un `if` abierto. Cada marco lleva su flag `else_seen`."""
    stack = []
    for m in re.finditer(
        r"(?i)\b(if|foreach|while|function|macro|block|else|elseif|"
        r"endif|endforeach|endwhile|endfunction|endmacro|endblock)\s*\(",
        clean,
    ):
        name = m.group(1).lower()
        line = clean.count("\n", 0, m.start()) + 1
        if name in CMAKE_BLOCKS:
            stack.append((name, line, False))
        elif name in ("else", "elseif"):
            if not stack or stack[-1][0] != "if":
                problems.append(
                    f"{path}: linea {line}: {name} fuera de un bloque if "
                    f"(nos mordio en #29: un endif() borrado deja el "
                    f"anidado roto)"
                )
                return
            if stack[-1][2]:
                problems.append(
                    f"{path}: linea {line}: {name} tras un else() del "
                    f"mismo if (CMake: 'Flow control statements are not "
                    f"properly nested')"
                )
                return
            if name == "else":
                stack[-1] = (stack[-1][0], stack[-1][1], True)
        else:  # cierre
            opener = CMAKE_CLOSERS[name]
            if not stack or stack[-1][0] != opener:
                problems.append(
                    f"{path}: linea {line}: {name} sin {opener} abierto "
                    f"(nos mordio en #29: un endif() borrado deja el "
                    f"anidado roto)"
                )
                return
            stack.pop()
    for name, line, _else_seen in stack:
        problems.append(
            f"{path}: linea {line}: {name} sin cerrar "
            f"(falta {CMAKE_BLOCKS[name]}; nos mordio en #29)"
        )


def check_cmake_source_listed(path, problems):
    """Un .cpp nuevo bajo src/graphics/ tiene que estar listado en el
    CMakeLists que lo compila (ronda 29, A5-R29-02).

    Las listas de fuentes son EXPLICITAS (nada de glob): un fichero
    .cpp nuevo que nadie lista no se compila nunca, y nada lo delata
    hasta el tripwire de CI (un run entero despues). Es el fallo que
    T1/T2 pueden cometer al anadir shader_table.cpp o el warm-up bajo
    src/graphics/vulkan/ (o d3d12/) sin tocar REXGPU_XENOS_VULKAN_SOURCES
    (o _D3D12_SOURCES) de src/graphics/CMakeLists.txt. La puerta lo caza
    antes de pushear. Solo .cpp: los headers NO se listan en ningun
    CMakeLists (208 headers bajo src/graphics/, 0 listados), y un .cpp
    puede vivir en la lista del target que lo compila aunque su
    directorio sea otro (pipeline/texture/*.cpp y xenos.cpp se compilan
    desde src/core/CMakeLists.txt, no desde src/graphics/CMakeLists.txt):
    por eso se aceptan las dos listas. Verificado: los 56 .cpp actuales
    bajo src/graphics/ estan en una de las dos (50 + 6), 0 falsos
    positivos. Si el arbol no se resuelve en disco (ruta fuera del SDK
    o CMakeLists ausente), no se marca nada: la puerta nunca bloquea
    un fichero que no puede ubicar."""
    if not path.endswith(".cpp"):
        return
    ap = os.path.abspath(path)
    parts = ap.split(os.sep)
    if "src" not in parts or "graphics" not in parts:
        return
    # Raiz src/: el ancestro que contiene graphics/CMakeLists.txt y
    # core/CMakeLists.txt, con el fichero bajo graphics/.
    src_root = None
    cur = os.path.dirname(ap)
    for _ in range(8):
        if (os.path.isfile(os.path.join(cur, "graphics", "CMakeLists.txt"))
                and os.path.isfile(os.path.join(cur, "core", "CMakeLists.txt"))
                and ap.startswith(cur + os.sep + "graphics" + os.sep)):
            src_root = cur
            break
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    if src_root is None:
        return
    rel_graphics = os.path.relpath(ap, os.path.join(src_root, "graphics"))
    rel_src = os.path.relpath(ap, src_root)
    # Listas sin comentarios: un nombre que solo aparece en un comentario
    # (# xboxkrnl/cert_monitor.cpp, TODO JIT) NO es estar listado.
    def _listed(list_path, rel):
        try:
            text = open(list_path, encoding="utf-8").read()
        except OSError:
            return False
        nocmt = "\n".join(line.split("#", 1)[0] for line in text.split("\n"))
        return re.search(r"(?<![\w.-])" + re.escape(rel) + r"(?![\w.])",
                         nocmt) is not None
    if _listed(os.path.join(src_root, "graphics", "CMakeLists.txt"),
               rel_graphics):
        return
    if _listed(os.path.join(src_root, "core", "CMakeLists.txt"), rel_src):
        return
    problems.append(
        f"{path}: .cpp nuevo bajo src/graphics/ sin listar en "
        f"src/graphics/CMakeLists.txt ni en src/core/CMakeLists.txt "
        f"(no se compila: anadirlo a REXGPU_XENOS_VULKAN_SOURCES o a la "
        f"lista que lo compile; nos morderia en R29 con la tabla T1 o "
        f"el warm-up T2)"
    )


def check_duplicate_named_args(src, path, problems):
    """Dentro de cada llamada, un argumento nombrado no se repite.
    Cuenta `nombre =` solo a profundidad de parentesis 1 y fuera de
    llaves (asi no confunde asignaciones dentro de lambdas)."""
    lines = src.split("\n")
    n = len(src)
    i = 0
    while i < n:
        if src[i] == "(":
            # (Ronda 30, A5-R30-05.) Una cabecera `for (...)` no es
            # una llamada: init y update asignan el MISMO nombre por
            # construccion (for (size_t i = 0; ...; i = i + 8)) y el
            # escaneo las marcaba como argumento duplicado (7 FPs
            # vivos en el arbol: phase, c, i, cf_index, it,
            # mcontext_extension, node). Las llamadas ANIDADAS dentro
            # de la cabecera se siguen escaneando: el bucle avanza de
            # 1 en 1 (ronda 24, A5-R24-01) y cada `(` interior se
            # escanea como su propia llamada. `for` es palabra
            # reservada en Kotlin/Java/C++/CMake, asi que no es el
            # nombre de ninguna llamada real; la palabra previa se
            # toma maximal ([A-Za-z0-9_]) para no confundir `before(`.
            _k = i - 1
            while _k >= 0 and src[_k] in " \t\n":
                _k -= 1
            _j = _k
            while _j >= 0 and (src[_j].isalnum() or src[_j] == "_"):
                _j -= 1
            if src[_j + 1:_k + 1] == "for":
                i += 1
                continue
            depth = 1
            brace = 0
            seen = {}
            j = i + 1
            start_line = src.count("\n", 0, i) + 1
            while j < n and depth > 0:
                c = src[j]
                if c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                elif c == "{":
                    brace += 1
                elif c == "}":
                    brace -= 1
                elif depth == 1 and brace == 0:
                    # Un argumento nombrado es `nombre = valor`. No
                    # confundir con: tipo con valor por defecto en
                    # una declaracion (`p: Int = 0` -> la `Int` va
                    # tras `:`), ni con comparaciones (`==`, `!=`).
                    m = re.match(r"(?<![=!])([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)", src[j:])
                    if m:
                        # Mirar hacia atras: si antes del nombre hay
                        # un `:`, es un tipo (`p: Tipo = ...`); si hay
                        # una flecha `->`, es el retorno de un tipo
                        # funcion (`() -> Unit = {}`); si hay un `.`,
                        # es una asignacion a propiedad; si hay un `-`,
                        # es un flag con `=` (CMake: `-Wl,-z,max-page-
                        # size=16384` en app/CMakeLists.txt:84 -- el
                        # nombre `size` aparece dos veces en la misma
                        # llamada y el gate lo marcaba como argumento
                        # duplicado; ronda 23, A5-R23-02). Ninguno es
                        # un argumento nombrado.
                        k = j - 1
                        while k >= 0 and src[k] in " \t\n":
                            k -= 1
                        if k >= 0 and src[k] in ":.-":
                            j += len(m.group(0))
                            continue
                        if k >= 1 and src[k] == ">" and src[k - 1] == "-":
                            j += len(m.group(0))
                            continue
                        name = m.group(1)
                        line = src.count("\n", 0, j) + 1
                        if name in seen:
                            problems.append(
                                f"{path}: linea {line}: argumento '{name} =' duplicado "
                                f"en la misma llamada (primero en linea {seen[name]})"
                            )
                        else:
                            seen[name] = line
                        j += len(m.group(0))
                        continue
                j += 1
            # (Ronda 24, A5-R24-01.) NO saltar hasta el cierre de la
            # llamada (i = j): una llamada ANIDADA dentro de los
            # parentesis (p. ej. Text(text = format(a = 1, a = 2)))
            # tiene sus argumentos a profundidad 2 del escaneo exterior
            # y nunca se escaneaba como llamada propia -- un duplicado
            # dentro pasaba la puerta en verde. Avanzar solo 1 caracter
            # hace que cada `(` se escanee como su propia llamada (el
            # escaneo exterior ya registro sus argumentos de profundidad
            # 1; el interior registra los suyos sin falsos duplicados
            # entre llamadas distintas).
            i += 1
        else:
            i += 1


def check_composable_placement(src, path, problems):
    """@Composable va seguido de un fun (con sus modificadores y
    anotaciones intermedias), nunca de otro @Composable ni de otra cosa.

    (Ronda 28, A5-R28-02.) El regex viejo exigia que la linea terminara
    en `@Composable`: un `@Composable fun Foo()` en la misma linea y un
    `@Composable()` con parentesis no se veian en absoluto, asi que un
    duplicado `@Composable @Composable fun` pasaba la puerta en verde
    y un `@Composable()` huerfano tambien. Ahora se busca cada
    @Composable que va como anotacion de funcion: al inicio de una
    linea (tras blancos) o tras otro @Composable en la misma linea. Un
    @Composable a mitad de linea (p. ej. el tipo `val c: @Composable
    () -> Unit`) es un uso como tipo, no una anotacion de funcion, y
    no se toca. Entre la anotacion y el fun se saltan blancos, otras
    anotaciones (con sus argumentos balanceados) y modificadores de
    fun (private, suspend, ...). Recibe el codigo LIMPIO: un
    @Composable dentro de un comentario o un string ya esta vaciado.
    """
    _FUN_MODS = {
        "public", "private", "protected", "internal", "suspend",
        "inline", "actual", "expect", "override", "tailrec",
        "operator", "infix", "external", "open", "abstract", "final",
    }

    def _line_no(pos):
        return src.count("\n", 0, pos) + 1

    def _skip_ws(p):
        while p < len(src) and src[p] in " \t\n\r":
            p += 1
        return p

    def _skip_parens(p):
        # p apunta a '(': saltar el grupo balanceado.
        depth = 1
        p += 1
        while p < len(src) and depth > 0:
            if src[p] == "(":
                depth += 1
            elif src[p] == ")":
                depth -= 1
            p += 1
        return p

    for m in re.finditer(r"@Composable\b", src):
        before = src[src.rfind("\n", 0, m.start()) + 1:m.start()]
        if before.strip() != "" and not re.fullmatch(
                r"(?:@Composable(?:\s*\(\s*\))?\s*)+", before):
            continue  # uso como tipo a mitad de linea, no anotacion
        line = _line_no(m.start())
        p = _skip_ws(m.end())
        if src[p:p + 2] == "()":
            p = _skip_ws(p + 2)
        while True:
            p = _skip_ws(p)
            if p >= len(src):
                problems.append(f"{path}: linea {line}: @Composable sin funcion debajo")
                break
            if src.startswith("@Composable", p) and (
                    p + 11 == len(src) or not (src[p + 11].isalnum() or src[p + 11] == "_")):
                problems.append(
                    f"{path}: linea {line}: @Composable duplicado "
                    f"(otro @Composable en linea {_line_no(p)} antes de ningun fun)"
                )
                break
            m2 = re.match(r"@\w+", src[p:])
            if m2:
                p = _skip_ws(p + m2.end())
                if p < len(src) and src[p] == "(":
                    p = _skip_parens(p)
                continue
            m3 = re.match(r"([A-Za-z_][A-Za-z0-9_]*)", src[p:])
            if m3 and m3.group(1) in _FUN_MODS:
                p = p + m3.end()
                continue
            if re.match(r"fun\b", src[p:]):
                break  # ok
            snippet = src[p:p + 60].split("\n")[0].strip()
            problems.append(
                f"{path}: linea {line}: @Composable no va seguido de un fun "
                f"(linea {_line_no(p)}: {snippet})"
            )
            break


def _kotlin_imports(src):
    """Imports de un .kt/.java como los ve el compilador.

    (Ronda 26, A5-R26-03.) El regex `^import\\s+([\\w.]+)` no casa `*`:
    un `import a.b.*` se capturaba como `a.b.` (con punto final y sin
    asterisco), asi que los chequeos de wildcard de check_layout_imports
    (`layout.*`, `ui.*`, `icons.*`) eran codigo muerto — siempre False —
    y un fichero con wildcard se marcaba como si le faltara el import
    (falso positivo en vivo: SDLDummyEdit.java usa `Context` con
    `import android.content.*;` y la puerta lo marcaba como falta).
    Normalizar `a.b.` -> `a.b.*` aqui, una sola vez, revive los tres
    chequeos muertos y permite reconocer el wildcard en
    check_missing_imports. Un `import a.b` normal captura `a.b` (sin
    punto final) y no se toca: el punto final solo viene del `*`."""
    raw = set(re.findall(r"^import\s+([\w.]+)", src, re.M))
    return {i + "*" if i.endswith(".") else i for i in raw}


def check_missing_imports(src, clean, path, problems):
    # (Ronda 25, A5-R25-04.) El uso y la definicion se miran sobre el
    # codigo LIMPIO (sin strings ni comentarios): una mencion en un
    # comentario o en un texto ("usa withStyle para...") no necesita
    # import y la puerta vieja la marcaba como falta (falso positivo
    # latente; ningun .kt real lo trae hoy). Paquete e imports siguen
    # sobre src (un import siempre es codigo).
    pkg = ""
    m = re.search(r"^package\s+([\w.]+)", src, re.M)
    if m:
        pkg = m.group(1)
    imports = _kotlin_imports(src)
    for ident, imp, where in REQUIRED_IMPORTS:
        # El archivo que DEFINE el identificador no necesita importarlo
        # (PerformanceProfile.kt define applyTo; falso positivo del #240).
        defines_it = re.search(rf"fun\s+(?:\w+\.)?{ident}\s*\(", clean)
        # (Ronda 26, A5-R26-03.) Dos formas de usar sin import que la
        # puerta vieja marcaba como falta: (a) el nombre CUALIFICADO
        # (`android.content.Context`, `androidx.compose.ui.text.withStyle`)
        # no necesita import — se quitan sus ocurrencias antes de buscar
        # el uso pelado (si el fichero usa AMBAS formas, la pelada sigue
        # necesitando el import y se marca igual); (b) el WILDCARD del
        # paquete (`import android.content.*`) cubre a todos sus miembros
        # (kotlinlang.org/docs/packages.html: el `*` importa todas las
        # entidades del ambito). Sin (b), SDLDummyEdit.java (uso real de
        # Context con `import android.content.*;`) se marcaba como falta.
        bare = re.sub(rf"\b{re.escape(imp)}\b", " ", clean)
        wildcard = "%s.*" % imp.rsplit(".", 1)[0]
        if (re.search(rf"\b{ident}\b", bare) and imp not in imports
                and wildcard not in imports and not defines_it):
            problems.append(
                f"{path}: falta import {imp} (se usa {ident}; nos mordio en {where})"
            )
    # Solo Kotlin: en C++ `double(d)` / `long(x)` son casts del lenguaje,
    # no las extensiones Json de online/Json.kt (falso positivo en
    # android_main.cpp:364, caza v1.4.2 ronda 2, 2026-11-13).
    if path.endswith(".kt") and pkg != "com.aurora.player.online":
        for ext in JSON_EXTS:
            fq = f"com.aurora.player.online.{ext}"
            bare = re.sub(rf"\b{re.escape(fq)}\b", " ", clean)
            if re.search(rf"\b{ext}\s*\(", bare):
                imp = fq
                if (imp not in imports
                        and "com.aurora.player.online.*" not in imports):
                    problems.append(
                        f"{path}: falta import {imp} (extension Json {ext}(...); nos mordio en #213)"
                    )


def check_experimental_apis(clean, path, problems):
    """APIs experimentales: al sacar codigo a un archivo nuevo, la
    anotacion @OptIn que lo cubria en el archivo viejo NO viaja con
    el. FlowRow es @ExperimentalLayoutApi (#233: 3 errores en
    SettingsLibrarySection.kt:50/79/100 por faltar el opt-in).
    Recibe el codigo LIMPIO: un @OptIn dentro de un comentario KDoc
    (SettingsSoundSection.kt:25) no es codigo y no debe saltar."""
    if re.search(r"\bFlowRow\s*\(", clean):
        # El opt-in puede llevar varias APIs en una sola anotacion
        # (@OptIn(ExperimentalMaterial3Api::class,
        # ExperimentalLayoutApi::class)), asi que se busca el nombre
        # dentro de cualquier @OptIn, no la forma de un solo argumento.
        covered = any(
            "ExperimentalLayoutApi::class" in args
            for args in re.findall(r"@(?:file:)?OptIn\s*\((.*?)\)", clean, re.S)
        )
        if not covered:
            problems.append(
                f"{path}: usa FlowRow sin @OptIn(ExperimentalLayoutApi::class) "
                f"(nos mordio en #233)"
            )


# (nombre dentro de @OptIn, import que debe existir)
OPTIN_IMPORTS = {
    "ExperimentalLayoutApi": "androidx.compose.foundation.layout.ExperimentalLayoutApi",
    "ExperimentalMaterial3Api": "androidx.compose.material3.ExperimentalMaterial3Api",
    "ExperimentalFoundationApi": "androidx.compose.foundation.ExperimentalFoundationApi",
}

# Modificadores de layout de androidx.compose.foundation.layout: si el
# archivo los usa, necesita el import (especifico o el * del paquete).
LAYOUT_MODIFIERS = [
    "fillMaxSize", "fillMaxWidth", "fillMaxHeight",
    "padding", "size", "height", "width",
    "wrapContentSize", "wrapContentWidth", "wrapContentHeight",
    "offset", "requiredSize", "requiredHeight", "requiredWidth",
    "aspectRatio",
]


def _modifier_roots(bare):
    """Raices de cadenas de modificadores: el objeto `Modifier` y toda
    variable declarada como `Modifier`.

    (Ronda 31, A5-R31-03.) `modifier: Modifier` (parametro/propiedad),
    `x = Modifier` (inicializacion/asignacion) y el propio `Modifier`.
    La `:` y el `=` son los de una declaracion: `x == Modifier` no
    casa (el segundo `=` no va precedido de palabra) ni `x !=
    Modifier` (la `!` no es `=`). Un `case FOO:` seguido de `Modifier`
    en la linea siguiente daria una raiz `FOO` espuria, pero `FOO`
    nunca es receptor de una cadena en codigo valido: inocuo."""
    roots = {"Modifier"}
    for m in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*:\s*Modifier\b",
                         bare):
        roots.add(m.group(1))
    for m in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*Modifier\b",
                         bare):
        roots.add(m.group(1))
    return roots


def _modifier_chain_calls(bare):
    """Nombres llamados en cadenas de modificadores (`Modifier....`).

    (Ronda 31, A5-R31-03.) Desde cada raiz se sigue la cadena
    `.nombre(...)` / `.nombre { ... }` / `.nombre` (propiedad, p. ej.
    el `INSTANCE` de Java) con parentesis y llaves balanceados: solo
    esos nombres son llamadas a modificadores. Un `.size(` / `.width(`
    / `.height(` sobre cualquier otro receptor (una lista, un Rect,
    ...) no entra aqui y ya no se marca como falta de import de
    layout. Los strings y comentarios ya estan vaciados en `bare`, asi
    que el conteo de parentesis/llaves no se confunde con texto.
    (Ronda 32, A5-R32-01.) Un eslabon tambien puede ser `?.` (safe-call
    sobre un `Modifier?`, p. ej. `modifier?.fillMaxSize()`) o `!!`
    (non-null assertion, `modifier!!.fillMaxSize()`): sin ellos, una
    cadena que usa un modificador de layout por esa via pasaba la
    puerta en verde sin el import (falso negativo verificado en
    sintetico). Un `?` que no va seguido de `.` (`?:`, Elvis) no es
    un eslabon y corta la cadena, igual que un `!!` sin `.` detras."""
    found = set()
    roots = _modifier_roots(bare)
    n = len(bare)
    for m in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", bare):
        if m.group(1) not in roots:
            continue
        i = m.end()
        while True:
            j = i
            while j < n and bare[j] in " \t\n\r":
                j += 1
            if j >= n:
                break
            if bare[j] == "?" and j + 1 < n and bare[j + 1] == ".":
                # Safe-call `?.`: el `?` y el `.` van pegados (un solo
                # token); un `?` seguido de otra cosa (`?:`) no es
                # eslabon y corta la cadena.
                j += 2
            elif bare[j:j + 2] == "!!":
                # Non-null assertion `!!`: tras ella puede haber
                # blancos antes del `.` (`x!! .foo()` es valido).
                j += 2
                while j < n and bare[j] in " \t\n\r":
                    j += 1
                if j >= n or bare[j] != ".":
                    break
                j += 1
            elif bare[j] == ".":
                j += 1
            else:
                break
            k = j
            while k < n and bare[k] in " \t\n\r":
                k += 1
            m2 = re.match(r"([A-Za-z_][A-Za-z0-9_]*)", bare[k:])
            if not m2:
                break
            name = m2.group(1)
            p = k + m2.end()
            while p < n and bare[p] in " \t\n\r":
                p += 1
            if p < n and bare[p] == "(":
                found.add(name)
                depth = 1
                p += 1
                while p < n and depth > 0:
                    if bare[p] == "(":
                        depth += 1
                    elif bare[p] == ")":
                        depth -= 1
                    p += 1
                i = p
            elif p < n and bare[p] == "{":
                # Lambda sin parens (.clickable { }): no es un
                # modificador de la lista (todos llevan parens), pero
                # la cadena sigue tras la lambda.
                depth = 1
                p += 1
                while p < n and depth > 0:
                    if bare[p] == "{":
                        depth += 1
                    elif bare[p] == "}":
                        depth -= 1
                    p += 1
                i = p
            else:
                # Propiedad en la cadena (.INSTANCE): se sigue.
                i = p
    return found


def check_layout_imports(clean, src, path, problems):
    """Imports de layout que el gate viejo no cazaba (#253: faltaban
    Arrangement y el import de ExperimentalLayoutApi en
    SettingsLibrarySection.kt; #267/#268: faltaba el import del
    objeto Icons en SpotifyLoginDialog.kt). La deteccion de uso va
    sobre el codigo limpio (sin strings ni comentarios)."""
    # (Hunt v1.4.6, ronda 29, A5-R29-01.) Solo Kotlin/Java: todos los
    # chequeos de abajo son imports de Compose (Arrangement, Alignment,
    # Icons, Modifier.*), que solo existen en .kt/.java. En C++ el
    # guarda `uses_compose` se disparaba con cualquier identificador
    # que contuviera "Modifier" (DepthStencilMode::kNoModifiers en
    # pipeline_cache.cpp:1375) combinado con un `.size(` cualquiera, y
    # la puerta marcaba el .cpp como si le faltara un import de layout
    # (falso positivo en vivo en pipeline_cache.cpp, el fichero de T2;
    # reproducido en un fichero T2 sintetico). check_missing_imports /
    # check_experimental_apis / check_composable_placement no se tocan:
    # sus identificadores (withStyle, FlowRow, ...) no aparecen en el
    # arbol C++ (grep 0 en src/graphics/).
    if not path.endswith((".kt", ".kts", ".java", ".gradle")):
        return
    # (Ronda 26, A5-R26-03.) Los imports vienen de _kotlin_imports, que
    # normaliza el wildcard (`a.b.*`): sin eso, los `".*"` de abajo eran
    # codigo muerto (el regex `[\w.]+` nunca captura el `*`) y un
    # fichero con `import androidx.compose.foundation.layout.*` se
    # marcaba como si le faltara el import de layout.
    # (Ronda 28, A5-R28-01.) Uso CUALIFICADO no necesita import: un
    # fichero que usa Arrangement/Alignment/Icons por su nombre completo
    # (androidx.compose....Arrangement.) se marcaba como si le faltara
    # el import (falso positivo; mismo patron que check_missing_imports
    # ya aplica al nombre cualificado). Se quitan esas ocurrencias
    # antes de buscar el uso pelado; si el fichero usa AMBAS formas, la
    # pelada sigue necesitando el import y se marca igual. Lo mismo
    # para las llamadas a modificadores por su nombre completo
    # (androidx.compose.foundation.layout.fillMaxSize(...)).
    bare = re.sub(r"\bandroidx\.compose\.foundation\.layout\.Arrangement\.", " ", clean)
    bare = re.sub(r"\bandroidx\.compose\.ui\.Alignment\.", " ", bare)
    bare = re.sub(r"\bandroidx\.compose\.material\.icons\.Icons\.", " ", bare)
    bare = re.sub(r"\bandroidx\.compose\.foundation\.layout\.\w+\s*\(", " (", bare)
    imports = _kotlin_imports(src)
    layout_wildcard = "androidx.compose.foundation.layout.*" in imports
    # @OptIn huerfano: la anotacion esta pero su import no. El import
    # tampoco hace falta si se usa el nombre CUALIFICADO dentro del
    # @OptIn o si el import WILDCARD del paquete ya lo cubre (p. ej.
    # `import androidx.compose.foundation.layout.*` cubre
    # ExperimentalLayoutApi): el viejo solo miraba el import exacto y
    # marcaba ambos casos como falta (falso positivo).
    for args in re.findall(r"@(?:file:)?OptIn\s*\((.*?)\)", clean, re.S):
        for name in re.findall(r"(\w+)::class", args):
            imp = OPTIN_IMPORTS.get(name)
            if not imp or imp in imports:
                continue
            if imp in args:
                continue  # nombre cualificado dentro del @OptIn
            wildcard = "%s.*" % imp.rsplit(".", 1)[0]
            if wildcard in imports:
                continue
            problems.append(
                f"{path}: @OptIn({name}::class) sin import {imp} "
                f"(nos mordio en #253)"
            )
    # Arrangement. / Alignment.
    if (
        re.search(r"\bArrangement\.", bare)
        and "androidx.compose.foundation.layout.Arrangement" not in imports
        and not layout_wildcard
    ):
        problems.append(
            f"{path}: usa Arrangement sin import "
            f"androidx.compose.foundation.layout.Arrangement (nos mordio en #253)"
        )
    if (
        re.search(r"\bAlignment\.", bare)
        and "androidx.compose.ui.Alignment" not in imports
        and "androidx.compose.ui.*" not in imports
    ):
        problems.append(
            f"{path}: usa Alignment sin import androidx.compose.ui.Alignment "
            f"(nos mordio en #253)"
        )
    # Modificadores de Modifier (fillMaxSize, padding, size, ...).
    # (Ronda 31, A5-R31-03.) Solo si la llamada va en una cadena de
    # modificadores (Modifier.... o <var>: Modifier ...): `.size(`,
    # `.width(` o `.height(` aparecen en cualquier codigo (.size() de
    # una lista, .width()/.height() de un Rect) y sin esta guarda el
    # gate marcaba un fichero Compose valido como si le faltara el
    # import de layout (falso positivo verificado en sintetico: un
    # @Composable con items.size() / rect.width() sin import de layout
    # no usa ningun modificador). La guarda vieja (`uses_compose`: la
    # palabra "Modifier" o "androidx.compose" en el fichero) no
    # bastaba: un fichero que usa Modifier solo para background /
    # clickable (que no son de layout) y llama a rect.width() se
    # marcaba igual. Agujero conocido (hunt 2, P2-2): un proyecto que
    # haga typealias de Modifier (sin la palabra "Modifier" ni
    # "androidx.compose" en el texto) pasa este gate llamando a
    # `.size(` sin import. Ningun proyecto actual usa ese alias
    # (grep 0); si alguno lo usa algun dia, anadir un tercer
    # disparador.
    used = [m for m in LAYOUT_MODIFIERS if m in _modifier_chain_calls(bare)]
    if used and not layout_wildcard:
        missing = [
            m for m in used
            if f"androidx.compose.foundation.layout.{m}" not in imports
        ]
        if missing:
            problems.append(
                f"{path}: usa Modifier.{', '.join(missing)} sin import de "
                f"androidx.compose.foundation.layout (nos mordio en #253)"
            )
    # Icons.Filled.X necesita el import del objeto Icons, no solo el
    # del icono (el import filled.X solo NO basta: #267/#268).
    if (
        re.search(r"\bIcons\.", bare)
        and "androidx.compose.material.icons.Icons" not in imports
        and "androidx.compose.material.icons.*" not in imports
    ):
        problems.append(
            f"{path}: usa Icons.* sin import androidx.compose.material.icons.Icons "
            f"(nos mordio en #267/#268)"
        )


def _yaml_load_no_dup(stream):
    """yaml.safe_load que rechaza claves duplicadas en un mapping.

    (Ronda 25, A5-R25-01.) PyYAML acepta en silencio dos veces la misma
    clave y se queda con la ULTIMA: un `id:` o un `name:` duplicado en
    un paso del workflow (o un `jobs:` duplicado arriba) borra el
    primero sin ningun error, y el run corre con el paso equivocado o
    sin el. Es la misma idea que yamllint (regla key-duplicates). Las
    claves de fusion `<<` quedan exentas: una clave explicita que pisa
    una fusionada es legal en YAML (la explicita gana). El loader se
    define aqui dentro (tras `import yaml`) para que check_push.py siga
    importandose en una VM sin PyYAML: sin yaml, la rama YAML ya avisa
    "YAML invalido" y el resto de chequeos sigue funcionando."""
    import yaml

    class _NoDupLoader(yaml.SafeLoader):
        pass

    def _construct_mapping(loader, node):
        seen = set()
        for k_node, _v_node in node.value:
            if k_node.tag == "tag:yaml.org,2002:merge":
                continue
            key = loader.construct_object(k_node, deep=True)
            # (Ronda 32, A5-R32-13.) La guarda vieja solo miraba
            # claves str/int: una clave float duplicada (`1.5:` dos
            # veces) la aceptaba PyYAML en silencio (ultima gana) y la
            # puerta pasaba en verde. Ahora se comprueba cualquier
            # clave hasheable (float, bool, None, tupla, ...); una
            # clave NO hasheable (un mapping o lista como clave
            # compleja) no puede ni construir el mapping en PyYAML y
            # se deja pasar sin marcar duplicado.
            try:
                if key in seen:
                    raise yaml.constructor.ConstructorError(
                        None, None,
                        "clave duplicada %r en el mapping" % key,
                        k_node.start_mark)
                seen.add(key)
            except TypeError:
                pass
        return yaml.SafeLoader.construct_mapping(loader, node, deep=True)

    _NoDupLoader.add_constructor(
        yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)
    return yaml.load(stream, Loader=_NoDupLoader)


def check_file(path):
    problems = []
    if path.endswith((".yml", ".yaml")):
        # Los chequeos de corchetes son para .kt/.cpp/.sh: en YAML los
        # parentesis de comentarios y de ${{ }} dan falsos positivos
        # (el workflow del HEAD remoto ya fallaba la puerta en la linea
        # 19 por un parentesis de comentario, caza v1.4.2, 2026-11-13).
        # Para YAML la validacion es el parseo + bash -n de los bloques
        # run: con shell bash (ronda 24, A5-R24-02).
        try:
            import yaml
            data = _yaml_load_no_dup(open(path, encoding="utf-8"))
        except Exception as e:
            problems.append(f"{path}: YAML invalido: {e}")
            return problems
        check_workflow_bash_blocks(data, path, problems)
        return problems
    src = open(path, encoding="utf-8").read()
    is_cmake, is_python, is_kotlin, is_shell, is_java = _strip_flags(path)
    # (Ronda 22, A5-R22-01.) La sintaxis Python va primero y, si falla,
    # es el unico problema del fichero: el resto de chequeos opera sobre
    # codigo roto y solo anadiria ruido.
    if is_python and not check_python_syntax(src, path, problems):
        return problems
    # (Ronda 25, A5-R25-02.) Contrabarras en snippets de guardia: va
    # despues de la sintaxis (tokenize exige codigo valido) y no aborta
    # el resto de chequeos (un escape doble es un problema mas).
    if is_python:
        check_guard_string_escapes(src, path, problems)
    # (Ronda 23, A5-R23-03.) Lo mismo para shell: bash -n va primero y,
    # si falla, es el unico problema del fichero.
    if path.endswith(".sh") and not check_shell_syntax(path, problems):
        return problems
    # (Ronda 25, A5-R25-05.) Heredocs Python del .sh: van despues de
    # bash -n (si el shell esta roto, este chequeo ni se corre) y no
    # abortan el resto de chequeos.
    if path.endswith(".sh"):
        check_python_heredocs(src, path, problems)
    # Todos los chequeos van sobre el codigo limpio (sin strings ni
    # comentarios) para que un `=` o un `{` dentro de un texto no
    # se confunda con codigo real.
    clean = _strip_code(src, is_cmake=is_cmake, is_python=is_python,
                        is_kotlin=is_kotlin, is_shell=is_shell,
                        is_java=is_java)
    check_brackets(clean, path, problems)
    check_duplicate_named_args(clean, path, problems)
    check_composable_placement(clean, path, problems)
    check_missing_imports(src, clean, path, problems)
    check_experimental_apis(clean, path, problems)
    check_layout_imports(clean, src, path, problems)
    # (Ronda 23, A5-R23-02.) Balance de bloques CMake: check_brackets
    # solo cuenta parentesis y el run #29 murio con 7 if / 6 endif.
    # (Ronda 31, A5-R31-01.) No en plantillas `*.*.cmake`: su `if` es
    # del lenguaje destino, no de CMake (los 3 FPs vivos de las
    # plantillas Java).
    if is_cmake and not _is_cmake_template(path):
        check_cmake_blocks(clean, path, problems)
    # (Ronda 29, A5-R29-02.) Un .cpp nuevo bajo src/graphics/ sin
    # listar en el CMakeLists que lo compila no se compila nunca: CI
    # en verde y T1/T2 ausentes del binario (el tripwire de fuente no
    # lo cazaria). Solo .cpp: los headers no se listan en ningun
    # CMakeLists.
    check_cmake_source_listed(path, problems)
    return problems


def main():
    all_problems = []
    for path in sys.argv[1:]:
        all_problems += check_file(path)
    if all_problems:
        print(f"NO PASA ({len(all_problems)} problemas):")
        for p in all_problems:
            print("  " + p)
        return 1
    print(f"OK ({len(sys.argv[1:])} archivos, sin problemas)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
