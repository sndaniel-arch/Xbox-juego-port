#!/usr/bin/env python3
"""check_wc_sync.py — F0: verifica que la WC sea byte-identica al repo @ HEAD.

Version 2 (run #16). La v1 solo comparaba los archivos RASTREADOS contra
la WC y nunca enumeraba la WC, asi que no veia archivos que existen SOLO
en la WC y nunca se pushearon. Pero enumerar la WC a ciegas da miles de
falsos positivos (la WC tiene ~23000 archivos: el SDK y sus thirdparty).
La v2 usa el estado git de los dos checkouts que componen la WC:

  Direccion 1 — TRACKED -> WC: cada archivo rastreado en nuestro repo
  bajo tools/rexauto/android/ se compara byte a byte con la WC
  (OK / DIFIEREN / FALTAN EN WC). Es el check viejo, que sigue.
  Desde A5-R8-02 tambien tools/rexauto/tools/ (1b) y los workflows de
  .github/workflows/ + .circleci/config.yml (1c; antes solo el workflow
  de recompilacion, ampliado en A5-R22-03); desde A5-R18-01 tambien
  tools/guard_r15_col.py y tools/localize_fix_col.py (1d).

  Direccion 2 — WC -> repo (nueva, la que caza el caso D2): en cada
  checkout, los archivos MODIFICADOS (M) o NUEVOS (??) respecto a su HEAD
  son cambios locales, y un build fresco (upstream + parches + overlay)
  solo los recupera si estan en nuestro repo. Reglas por checkout:
    - rexauto (~/workspace/col-recomp/tools/rexauto, HEAD dac49b33):
      todo M/?? bajo android/ (sin android/sdk/) debe estar en nuestro
      repo; si no, es EXTRA EN WC. No hay parches sobre rexauto: el
      overlay es el unico que modifica. Los UPSTREAM_PINNED (A5-R19-09)
      tambien son EXTRA si se modifican: el FULL los lee desde la WC.
    - SDK (WC/sdk/rexglue-sdk, HEAD v0.10.0): los 11 parches se aplican
      como cambios sin commitear, asi que un M cubierto por un parche
      (algun *.patch lo toca) se recupera en CI al aplicar el parche y NO
      es EXTRA; un M que ningun parche toca y no esta en nuestro repo SI
      es EXTRA (edicion a mano sin pushear). Un ?? que no esta en nuestro
      repo es EXTRA (ningun parche anade archivos nuevos).
  CORRECCION D2 (2026-11-18): los 3 Java del mando (PadInputBridge,
  PadSettings, PadTheme) NO son EXTRA: son archivos de upstream rexauto
  @ dac49b33 sin modificar en la WC (SHA identicos a HEAD), asi que un
  build fresco los trae de upstream. La caza original los marco solo
  porque no estan en nuestro repo; este script ya no los marca.

Uso:
  python3 check_wc_sync.py [--commit <sha>] [--wc <dir>] [--tree-file <json>]
  --commit: SHA del HEAD del repo a comparar. Si NO se pasa, se resuelve
    el HEAD real de main por API (GET /repos/<repo>/refs/heads/main).
    NUNCA hay un default fijado: el default 45bfe8c (ronda run #16) quedo
    obsoleto y daba un rojo falso (7 DIFIEREN + 19 EXTRA) al correr sin
    --commit. Si la API falla y no se paso --commit, el script aborta
    con error claro pidiendo --commit explicito.
  --tree-file: JSON del arbol del repo (GET
    /repos/<repo>/git/trees/<commit>?recursive=1), si la API no tiene cuota.

Sale 0 solo si DIFIEREN == 0, FALTAN == 0 y EXTRA == 0.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = "sndaniel-arch/Xbox-juego-port"
PREFIX = "tools/rexauto/android/"
# (A5-R8-02, ronda 8.) El F0 solo cubria tools/rexauto/android/ y la WC
# traia ci_sdk.py/ci_fetch.py upstream obsoletos sin que nadie lo notara.
# Desde aqui tambien se comparan los archivos trackeados bajo
# tools/rexauto/tools/ (ci_sdk.py, ci_fetch.py, android_sdk.sh) y el
# workflow, contra la WC.
TOOLS_PREFIX = "tools/rexauto/tools/"
# (A5-R22-03, ronda 22.) Direccion 1c ya no nombra un solo workflow:
# se comparan TODOS los ficheros bajo .github/workflows/ y
# .circleci/config.yml (ver el bucle en main()).
CI_CONFIG_PREFIXES = (".github/workflows/", ".circleci/")
# (A5-R18-01, ronda 18.) Scripts en tools/ raiz que consumen CI y el FULL
# (guard_r15_col.py, localize_fix_col.py). Estan trackeados pero fuera de
# PREFIX y TOOLS_PREFIX, asi que F0 no los comparaba: una WC con la guardia
# vieja pasaba F0 y solo el tripwire (que solo cuenta marcadores) la
# delataria si cambiaba el conteo.
TOOLS_ROOT_FILES = [
    "tools/guard_r15_col.py",
    "tools/localize_fix_col.py",
]
# (Ronda 26, A5-R26-04.) buddy.yml: pipeline de Buddy importado (sonda
# 577613 + build 577614, 2026-11-15) — una CI viva fuera de
# .github/workflows/ que F0 no comparaba: una edicion local sin pushear
# pasaba F0 en verde. Trackeado en la raiz del repo (verificado @ 1d2ef22:
# WC == remoto, SHA 0a055b0f...); la WC lo trae, asi que se compara igual
# que los ficheros de tools/ raiz (direccion 1d).
CI_ROOT_FILES = [
    "buddy.yml",
]
REXAUT_ROOT = Path.home() / "workspace/col-recomp/tools/rexauto"
COLRECOMP_ROOT = REXAUT_ROOT.parent.parent
# Archivos que existen en la WC por construccion y nunca van al repo.
IGNORE_EXTRA = {".patches-applied", ".hook-fallback-applied"}
# Cambios locales que NUNCA se pushean: gradle.properties lleva el
# truststore MITM y rutas /home/hatch de la VM; settings.gradle.kts anade
# el repo file:// local-maven. Ambos dicen LOCAL ONLY en su propio diff.
LOCAL_ONLY = {
    "tools/rexauto/android/gradle.properties",
    "tools/rexauto/android/settings.gradle.kts",
}
# (A5-R19-09, ronda 19.) Archivos del checkout rexauto que el pipeline
# lee DESDE LA WC (no desde un checkout fresco): la title DB upstream es
# la referencia del gate A5-R19-02 del script FULL, asi que una edicion
# local en la WC corromperia esa referencia sin que CI lo notara (CI la
# lee de su propio checkout fresco del pin). Una modificacion local va a
# EXTRA (fallo), no a FUERA_DEL_ALCANCE.
UPSTREAM_PINNED = {
    "tools/rexauto/tools/xbox360_titles.json",
}


def _fetch_bytes(url, timeout, attempts=3):
    """GET con reintento solo ante fallos transitorios (sin red, timeout,
    HTTP 429 o 5xx). Un 404 u otro 4xx es permanente y falla al primer
    intento: reintentarlo solo quemaria cuota de API. Sin reintento, un
    blip de red en medio de los ~250 raw de la direccion 1 daba un
    DIFIEREN falso (HTTPError) o un crash (URLError/timeout): rojo
    falso, nunca verde falso, pero una verificacion tirada a la basura.
    (Ronda 20, A5-R20-06; mismo patron x3 que el resto del pipeline.)
    En el camino normal (exito al primer intento) no hay espera extra.
    """
    # Ronda 22 (2026-11-26): urllib se cuelga 60 s en CADA raw de
    # raw.githubusercontent.com a traves del proxy de salida (4/4 pruebas:
    # TimeoutError con cualquier User-Agent e incluso solo-IPv4), mientras
    # curl trae el mismo fichero en ~1 s y la API si funciona con urllib.
    # El transporte pasa a curl, con la misma semantica de reintento
    # (429/5xx reintentables, otro 4xx permanente) y el mismo timeout.
    last = None
    for i in range(1, attempts + 1):
        try:
            p = subprocess.run(
                ["curl", "-sSL", "--max-time", str(timeout),
                 "-w", "\n%{http_code}", url],
                capture_output=True, timeout=timeout + 10)
        except subprocess.TimeoutExpired as e:
            last = e
            if i < attempts:
                time.sleep(5)
            continue
        try:
            body, code_s = p.stdout.rsplit(b"\n", 1)
            code = int(code_s)
        except ValueError:
            last = RuntimeError(f"curl: salida inesperada para {url}")
            if i < attempts:
                time.sleep(5)
            continue
        if code == 200:
            return body
        err = urllib.error.HTTPError(url, code, "HTTP %d" % code, None, None)
        if code in (0, 429, 500, 502, 503, 504):
            last = err
            if i < attempts:
                time.sleep(5)
            continue
        raise err
    raise last


def fetch_main_head():
    """HEAD real de main por API (J-22: sin default fijado)."""
    url = f"https://api.github.com/repos/{REPO}/git/refs/heads/main"
    return json.loads(_fetch_bytes(url, 30))["object"]["sha"]


def fetch_tree(commit):
    url = (f"https://api.github.com/repos/{REPO}/git/trees/"
           f"{commit}?recursive=1")
    return json.loads(_fetch_bytes(url, 60))


def fetch_raw(commit, path):
    url = f"https://raw.githubusercontent.com/{REPO}/{commit}/{path}"
    return _fetch_bytes(url, 60)


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def git_status(repo_dir):
    # (Ronda 24, A5-R24-04.) Fail-closed: si git falla (sin .git, .git
    # corrupto, git ausente), el stdout viene vacio y el codigo viejo
    # devolvia [] -- la direccion 2 pasaba en verde sin haber mirado
    # nada. Ahora se levanta RuntimeError y main() lo convierte en
    # ERROR + return 2 con veredicto (nunca un OK falso ni un traceback
    # sin resumen).
    try:
        out = subprocess.run(["git", "-C", str(repo_dir), "status", "--porcelain",
                            "-uall"],
                             capture_output=True, text=True, timeout=120)
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(f"git status fallo en {repo_dir}: {e}")
    if out.returncode != 0:
        raise RuntimeError(
            f"git status fallo en {repo_dir} (rc={out.returncode}): "
            f"{out.stderr.strip()[:200]}")
    entries = []
    for line in out.stdout.splitlines():
        if len(line) < 4:
            continue
        code, path = line[:2], line[3:]
        # "R  old -> new": nos quedamos con el destino.
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        entries.append((code.strip(), path))
    return entries


def patch_touched_paths(patches_dir):
    # (Ronda 30, A5-R30-02.) Ademas de `diff --git`, tambien se leen
    # los encabezados `--- a/<path>` / `+++ b/<path>`: dos parches no
    # traen `diff --git` (libadrenotools-8fae8ce-hook-fallback.patch es
    # un diff unificado plano y rexglue-sdk-v0.10.0-android.patch es
    # `diff -ruN`) y el viejo no veia NINGUNO de sus 23 ficheros
    # (52 paths en vez de 71, verificado): un fichero M tocado solo
    # por uno de ellos y sin trackear se marcaria EXTRA en falso
    # (hoy latente: los 22 modificados estan trackeados o ya cubiertos
    # por otro parche, y hook_impl.cpp esta limpio). El `+++` solo
    # vale si sigue inmediatamente a su `---` (una linea anadida con
    # contenido `++ b/...` se veria igual que un encabezado); si el
    # `---` es /dev/null (fichero nuevo), vale el `+++`.
    touched = set()
    for p in sorted(Path(patches_dir).glob("*.patch")):
        pending_old = None
        for line in p.read_text(errors="replace").splitlines():
            m = re.match(r"diff --git a/(\S+) b/(\S+)", line)
            if m:
                # (Ronda 32, A5-R32-12.) Un rename PURO de git (solo
                # `diff --git` + `similarity` + `rename from/to`, sin
                # lineas `---`/`+++`) dejaba el path NUEVO sin cubrir:
                # el rename sin staging llega como `D viejo` + `??
                # nuevo` y el nuevo se marcaba EXTRA en falso. La
                # rama `---`/`+++` ya anade ambos lados (R31-07); aqui
                # se anade tambien el lado `b/` (en una modificacion
                # normal viejo == nuevo y no cambia nada).
                touched.add(m.group(1))
                touched.add(m.group(2))
                pending_old = None
                continue
            m = re.match(r"--- (\S+)", line)
            if m:
                pending_old = m.group(1)
                continue
            m = re.match(r"\+\+\+ (\S+)", line)
            if m and pending_old is not None:
                old = pending_old[2:] \
                    if pending_old.startswith("a/") else pending_old
                new = m.group(1)[2:] \
                    if m.group(1).startswith("b/") else m.group(1)
                # (Ronda 31, A5-R31-07.) Un rename trae --- a/viejo /
                # +++ b/nuevo y el viejo solo anadia el VIEJO, pero git
                # status reporta el NUEVO (o, sin staging, `D viejo`
                # + `?? nuevo`): el fichero renombrado se marcaba
                # EXTRA en falso. Se anaden AMBOS lados (salvo
                # /dev/null: fichero nuevo o borrado). En una
                # modificacion normal viejo == nuevo y no cambia nada.
                # Un rename STAGED (`R`) sigue sin cubrirse: el codigo
                # `R` no esta en la tupla de la direccion 2b a
                # proposito (un parche que toca un path no explica que
                # se haya renombrado a mano); el caso cubierto es el
                # rename sin staging, que llega como `?? nuevo`.
                for _p in (old, new):
                    if _p != "/dev/null":
                        touched.add(_p)
                pending_old = None
                continue
            pending_old = None
    return touched


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", default=None,
                    help="SHA del HEAD del repo a comparar (por defecto: "
                         "HEAD real de main, resuelto por API)")
    ap.add_argument("--wc", default=str(REXAUT_ROOT / "android"))
    ap.add_argument("--tree-file", default=None)
    args = ap.parse_args()

    if args.commit is None:
        try:
            args.commit = fetch_main_head()
        except Exception as e:
            print(f"ERROR: no se pudo resolver el HEAD de main por API ({e}).")
            print("Pasa --commit <sha> explicito.")
            return 2
        print(f"HEAD de main resuelto por API: {args.commit}")

    wc = Path(args.wc)
    if args.tree_file:
        # (Ronda 30, A5-R30-01.) Un --tree-file que no se puede leer o
        # no es JSON valido abortaba con un traceback sin resumen
        # (FileNotFoundError / JSONDecodeError, verificado en vivo):
        # fail-closed por el codigo de salida (1), pero sin decir que
        # hacer. La guarda R28 (A5-R28-08) cubre el CONTENIDO vacio o
        # corrupto, no la LECTURA del fichero. Misma clase que
        # A5-R26-01/A5-R24-04: un fallo del chequeo se registra con
        # ERROR claro y return 2, nunca con un traceback.
        try:
            with open(args.tree_file, encoding="utf-8") as _tf:
                tree = json.load(_tf)
        except (OSError, ValueError) as e:
            print(f"ERROR: no se pudo leer el --tree-file "
                  f"{args.tree_file} ({type(e).__name__}: {e}). Pasa "
                  f"--tree-file con el JSON completo de GET "
                  f"/repos/SNDANIEL-ARCH/Xbox-juego-port/git/trees/"
                  f"<commit>?recursive=1")
            return 2
    else:
        try:
            tree = fetch_tree(args.commit)
        except Exception as e:
            print(f"ERROR: no se pudo leer el arbol del repo ({e}).")
            print("Pasa --tree-file con el JSON de "
                  "GET /repos/SNDANIEL-ARCH/Xbox-juego-port/git/trees/"
                  "<commit>?recursive=1")
            return 2

    tracked = sorted(p["path"] for p in tree.get("tree", [])
                     if p.get("type") == "blob")
    # (Ronda 28, A5-R28-08.) Un --tree-file vacio o corrupto ({}, sin
    # clave "tree", o con entradas sin path/type) dejaba `tracked` en
    # [] y la direccion 1 no comparaba NADA: con la WC limpia, la
    # direccion 2 tampoco encontraba nada y F0 salia con OK y el
    # mensaje "WC == repo @ <commit>" sin haber mirado un solo fichero
    # (verde falso, misma clase que A5-R24-04). La ruta por API no lo
    # produce (un 404 aborta antes en fetch_tree), pero la ruta
    # --tree-file si. Fail-closed: sin arbol no vacio y bien formado,
    # F0 aborta con error claro y pide un --tree-file completo.
    if not isinstance(tree, dict) or not isinstance(tree.get("tree"), list) \
            or not tree["tree"]:
        print("ERROR: el arbol del repo @ %s viene vacio o sin la clave "
              "'tree' (fichero --tree-file vacio o corrupto): la direccion 1 "
              "no puede verificar ningun fichero. Pasa --tree-file con el "
              "JSON completo de GET /repos/SNDANIEL-ARCH/Xbox-juego-port/"
              "git/trees/<commit>?recursive=1" % args.commit)
        return 2
    for _entry in tree["tree"]:
        if not isinstance(_entry, dict) or not isinstance(_entry.get("path"), str) \
                or not _entry.get("path") or not isinstance(_entry.get("type"), str):
            print("ERROR: el arbol del repo @ %s trae una entrada sin "
                  "'path'/'type' validos (%r): el --tree-file esta "
                  "corrupto. Pasa --tree-file con el JSON completo."
                  % (args.commit, _entry))
            return 2
    # (Ronda 25, A5-R25-08.) La API trunca el arbol recursivo si el repo
    # crece (flag `truncated`): con un arbol parcial, la direccion 1
    # compararia solo una parte de los ficheros y podria dar OK sin
    # haber mirado el resto (fail-open, misma clase que A5-R24-04).
    # Hoy truncated es false (417 entradas @ 12c3750); si algun dia es
    # true, F0 falla ruidoso y pide un --tree-file completo en vez de
    # verificar a medias.
    if tree.get("truncated"):
        print("ERROR: el arbol del repo @ %s viene truncado por la API "
              "(demasiadas entradas): la direccion 1 no puede verificar "
              "todos los ficheros. Pasa --tree-file con el JSON completo."
              % args.commit)
        return 2
    tracked_set = set(tracked)
    overlay = [p for p in tracked if p.startswith(PREFIX)]
    tools = [p for p in tracked if p.startswith(TOOLS_PREFIX)]
    print(f"RASTREADOS en el repo: {len(tracked)} "
          f"({len(overlay)} bajo {PREFIX}, {len(tools)} bajo {TOOLS_PREFIX})")

    # Direccion 1: tracked -> WC.
    ok, difieren, faltan = [], [], []
    for rel in overlay:
        local = wc / rel[len(PREFIX):]
        if not local.is_file():
            faltan.append(rel)
            continue
        try:
            remote = fetch_raw(args.commit, rel)
        except Exception as e:
            # (Ronda 23, A5-R23-04.) _fetch_bytes ya reintento 3 veces;
            # lo que llega aqui es un fallo de red persistente, no un
            # 404: HTTPError (4xx/5xx), TimeoutExpired (curl --max-time)
            # o RuntimeError (curl con salida inesperada, p. ej. codigo
            # 0 intermitente sin cuerpo). El codigo viejo solo cazaba
            # HTTPError, asi que un Timeout/RuntimeError abortaba F0 con
            # un traceback y sin resumen -- la verificacion moria sin
            # veredicto en vez de marcar los ficheros no verificados
            # como DIFIEREN. Un fallo de red nunca puede dar un OK
            # falso: DIFIEREN es la direccion fail-closed.
            print(f"AVISO: raw {rel} -> {type(e).__name__}: {e} "
                  f"(se trata como DIFIEREN)")
            difieren.append(rel)
            continue
        if sha256(local.read_bytes()) == sha256(remote):
            ok.append(rel)
        else:
            difieren.append(rel)
    # Direccion 1b (A5-R8-02): tools/rexauto/tools/ contra la WC.
    for rel in tools:
        local = REXAUT_ROOT / "tools" / rel[len(TOOLS_PREFIX):]
        if not local.is_file():
            faltan.append(rel)
            continue
        try:
            remote = fetch_raw(args.commit, rel)
        except Exception as e:
            # (Ronda 23, A5-R23-04.) _fetch_bytes ya reintento 3 veces;
            # lo que llega aqui es un fallo de red persistente, no un
            # 404: HTTPError (4xx/5xx), TimeoutExpired (curl --max-time)
            # o RuntimeError (curl con salida inesperada, p. ej. codigo
            # 0 intermitente sin cuerpo). El codigo viejo solo cazaba
            # HTTPError, asi que un Timeout/RuntimeError abortaba F0 con
            # un traceback y sin resumen -- la verificacion moria sin
            # veredicto en vez de marcar los ficheros no verificados
            # como DIFIEREN. Un fallo de red nunca puede dar un OK
            # falso: DIFIEREN es la direccion fail-closed.
            print(f"AVISO: raw {rel} -> {type(e).__name__}: {e} "
                  f"(se trata como DIFIEREN)")
            difieren.append(rel)
            continue
        if sha256(local.read_bytes()) == sha256(remote):
            ok.append(rel)
        else:
            difieren.append(rel)
    # Direccion 1d (A5-R18-01): tools/ raiz contra la WC; (A5-R26-04)
    # tambien buddy.yml (CI_ROOT_FILES), misma comparacion.
    for rel in TOOLS_ROOT_FILES + CI_ROOT_FILES:
        local = COLRECOMP_ROOT / rel
        if not local.is_file():
            faltan.append(rel)
            continue
        try:
            remote = fetch_raw(args.commit, rel)
        except Exception as e:
            # (Ronda 23, A5-R23-04.) _fetch_bytes ya reintento 3 veces;
            # lo que llega aqui es un fallo de red persistente, no un
            # 404: HTTPError (4xx/5xx), TimeoutExpired (curl --max-time)
            # o RuntimeError (curl con salida inesperada, p. ej. codigo
            # 0 intermitente sin cuerpo). El codigo viejo solo cazaba
            # HTTPError, asi que un Timeout/RuntimeError abortaba F0 con
            # un traceback y sin resumen -- la verificacion moria sin
            # veredicto en vez de marcar los ficheros no verificados
            # como DIFIEREN. Un fallo de red nunca puede dar un OK
            # falso: DIFIEREN es la direccion fail-closed.
            print(f"AVISO: raw {rel} -> {type(e).__name__}: {e} "
                  f"(se trata como DIFIEREN)")
            difieren.append(rel)
            continue
        if sha256(local.read_bytes()) == sha256(remote):
            ok.append(rel)
        else:
            difieren.append(rel)
    # Direccion 1c (A5-R8-02; ampliada A5-R22-03, ronda 22): TODOS los
    # ficheros de CI bajo .github/workflows/ y .circleci/ -- antes solo
    # el workflow de recompilacion. Los otros dos workflows son
    # superficies de dispatch vivas (assemble-full-release.yml publica
    # pre-releases de prueba; analyze-xex.yml es dispatchable aunque su
    # cabecera diga OBSOLETO) y una edicion local sin pushear pasaba F0
    # en verde: el dispatch corre la version del repo, asi que la
    # divergencia solo se delataria en el verify del run, no aqui. Un
    # workflow nuevo queda cubierto solo (el bucle enumera el arbol).
    # El resto de ficheros trackeados fuera de los prefijos (docs,
    # analysis, parches XenonRecomp, scripts FULL viejos, recomp/col.toml)
    # sigue fuera del alcance: ningun paso de CI ni del FULL los lee
    # (verificado en R22 contra el arbol @ 00fc14e: 75 ficheros, 0
    # insumos de build).
    for rel in sorted(p for p in tracked
                      if p.startswith(CI_CONFIG_PREFIXES)):
        local = COLRECOMP_ROOT / rel
        if not local.is_file():
            faltan.append(rel)
            continue
        try:
            remote = fetch_raw(args.commit, rel)
        except Exception as e:
            # (Ronda 23, A5-R23-04.) _fetch_bytes ya reintento 3 veces;
            # lo que llega aqui es un fallo de red persistente, no un
            # 404: HTTPError (4xx/5xx), TimeoutExpired (curl --max-time)
            # o RuntimeError (curl con salida inesperada, p. ej. codigo
            # 0 intermitente sin cuerpo). El codigo viejo solo cazaba
            # HTTPError, asi que un Timeout/RuntimeError abortaba F0 con
            # un traceback y sin resumen -- la verificacion moria sin
            # veredicto en vez de marcar los ficheros no verificados
            # como DIFIEREN. Un fallo de red nunca puede dar un OK
            # falso: DIFIEREN es la direccion fail-closed.
            print(f"AVISO: raw {rel} -> {type(e).__name__}: {e} "
                  f"(se trata como DIFIEREN)")
            difieren.append(rel)
            continue
        if sha256(local.read_bytes()) == sha256(remote):
            ok.append(rel)
        else:
            difieren.append(rel)

    # (Ronda 24, A5-R24-04.) La direccion 2 entera va en try: si
    # git_status falla, la direccion 2 NO se verifico y F0 sale con
    # ERROR + return 2, nunca con un OK que no miro la WC.
    try:
        # Direccion 2a: rexauto (sin android/sdk/).
        extra, fuera_alcance, cubierto_parche, solo_local = [], [], [], []
        for code, path in git_status(REXAUT_ROOT):
            if path.startswith("android/sdk/"):
                continue
            if path.startswith("android/"):
                rel = f"{PREFIX}{path[len('android/'):]}"
            else:
                # Fuera del overlay: nuestro repo tambien lleva archivos ahi
                # (p. ej. tools/rexauto/tools/android_sdk.sh).
                rel = f"tools/rexauto/{path}"
            if rel in tracked_set:
                continue
            if rel in LOCAL_ONLY:
                solo_local.append(f"rexauto {code} {rel}")
            elif rel in UPSTREAM_PINNED:
                extra.append(f"rexauto {code} {rel} (pin upstream, referencia del FULL)")
            elif path.startswith("android/"):
                extra.append(f"rexauto {code} {rel}")
            elif path.startswith("tools/"):
                # (Ronda 28, A5-R28-09.) tools/ es zona de insumos del
                # pipeline (ci_sdk.py, ci_fetch.py, android_sdk.sh):
                # un fichero NUEVO (??) o modificado (M) aqui que no
                # este trackeado en nuestro repo se perderia en un
                # build fresco si algun script del pipeline lo importa
                # o lo ejecuta, y el viejo lo archivaba como
                # "fuera del alcance" sin fallar (verde falso). Solo
                # fuera de android/ y de tools/ (app.py, baselines/,
                # docs del checkout upstream, que ningun paso nuestro
                # lee) sigue siendo fuera del alcance.
                extra.append(f"rexauto {code} {rel} (herramienta del pipeline, no trackeada)")
            else:
                fuera_alcance.append(f"{code} {path}")

        # Direccion 2b: SDK (parches cubren los M que tocan).
        sdk_dir = wc / "sdk/rexglue-sdk"
        patch_paths = patch_touched_paths(wc / "patches")
        for code, path in git_status(sdk_dir):
            if path in IGNORE_EXTRA:
                continue
            # Un submódulo modificado aparece como su propio directorio; no es un
            # archivo nuestro (android_sdk.sh los fija con submodule update).
            if (sdk_dir / path).is_dir():
                continue
            rel = f"{PREFIX}sdk/rexglue-sdk/{path}"
            if rel in tracked_set:
                continue
            # (Ronda 26, A5-R26-04.) Un parche tambien puede ANADIR un
            # fichero (git apply lo crea como ??, no como M) o BORRARLO
            # (D): el viejo solo cubria M y un fichero nuevo o borrado
            # aportado por un parche se marcaba EXTRA (falso positivo
            # latente; hoy ningun parche trae "new file mode" ni
            # "deleted file mode"). Un ?? o D que ningun parche toca
            # sigue siendo EXTRA.
            # (Ronda 31, A5-R31-08.) La tupla vieja ("M", "??", "D")
            # solo cubria el parche aplicado sin staging: si alguien
            # hace `git add` tras aplicar el parche (A/AM/MM/MD/AD),
            # el fichero del parche se marcaba EXTRA en falso. Un path
            # que algun parche toca se recupera en un build fresco sea
            # cual sea su estado de staging; `R`/`RM` quedan FUERA a
            # proposito (un parche que toca un path no explica que se
            # haya renombrado) y `U*` tampoco es estado de parche.
            if code in ("M", "??", "D", "A", "AM", "MM", "MD", "AD") \
                    and path in patch_paths:
                cubierto_parche.append(rel)
                continue
            extra.append(f"sdk {code} {rel}")

    except Exception as e:
        print(f"ERROR: no se pudo verificar la direccion 2 (WC -> repo): {e}.")
        print("La direccion 1 de arriba SI se verifico; la direccion 2 NO.")
        return 2

    print(f"OK: {len(ok)} | DIFIEREN: {len(difieren)} | "
          f"FALTAN EN WC: {len(faltan)} | EXTRA EN WC: {len(extra)} | "
          f"cubiertos por parche: {len(cubierto_parche)} | "
          f"solo local: {len(solo_local)}")
    if difieren:
        print("DIFIEREN:")
        for x in difieren:
            print(f"  {x}")
    if faltan:
        print("FALTAN EN WC:")
        for x in faltan:
            print(f"  {x}")
    if extra:
        print("EXTRA EN WC (cambio local sin pushear; un build fresco lo pierde):")
        for x in extra:
            print(f"  {x}")
    if solo_local:
        print("SOLO LOCAL (cambio de la VM, NUNCA se pushea):")
        for x in solo_local:
            print(f"  {x}")
    if fuera_alcance:
        print("FUERA DEL ALCANCE F0 (modificaciones locales fuera del overlay, "
              "no afectan al build del port):")
        for x in fuera_alcance:
            print(f"  {x}")
    if difieren or faltan or extra:
        return 1
    print(f"WC == repo @ {args.commit} + upstream + parches.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
