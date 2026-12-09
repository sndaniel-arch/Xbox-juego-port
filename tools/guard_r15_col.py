#!/usr/bin/env python3

# RONDA 21 (multi-target, familia sub_82461508 + P20-A2-01):
#   62 sitios en 58 funciones (A2-R20-01, diferido en R20): 25 RECOVER
#   (+136 ENTRY, forma A) + 37 SKIP-ONLY (+148, +156, otros offsets, MID).
#   Dos inserciones por sitio (Guard-A tras el stw / tras la carga, nunca
#   antes de la carga; Guard-B tras el `bl 61508`), mismo skip label.
#   Deteccion de aplicado POR TARGET (tag GUARD_R21_MT), no por fichero:
#   un fichero con la guardia vieja recibe sus targets MT nuevos en el
#   mismo pase. 147 marcadores MT en total (124 bloques + 23 DECLAREs
#   sub_82434368). P20-A2-01: 0 guardables en R21 (A4, INDETERMINADO).
#   Detalle y decisiones en hunt-v146-round21-fixes/RUNBOOK.md y
#   work-a2/DESIGN-multi-target.md (§9: Guard-A tras el stw; §10: r6).
# RONDA 22 (A2): crash (ii) de sub_82461508 fuera del censo R21 + hallazgo
#   hermano + laterales. 57 targets de insercion unica (marcador GUARD_R22):
#   10 SIBLING (getter lazy 3A728/3A7C0 devuelve 0 -> lwz r3,0(r31), fault
#   0x100000000, 5 funciones x 2 sitios, skip a etiqueta nueva antes del
#   `addi r3,r1,<temp>` previo a `bl 8BA00`); 47 crash-(ii) (61508 devuelve
#   0 si su Alloc(32) falla: 4 derefs directos +16/+12 y 43 mediados por
#   5E290/5E340/29648/296C8/29748/7B7E0, cada uno con skip auditado por
#   funcion: etiqueta existente o nueva antes del bloque de limpieza del
#   epilogo); 3 getter+8 (87838/84348/82F00, lwz rX,8(r3) tras 3A728);
#   7F780+148 y 818C8+148 (clase C148). Ademas: sub_824711B0+168 pasa de
#   SKIP-ONLY a RECOVER (receta Alloc(24,heap 4)+34368 de sub_82480EF8,
#   unica instancia idiomatica en el arbol; migracion R21->R22 en Fase 0b).
#   P20-A2-01 sigue INDETERMINADO (67/67): el dispatcher no se identifico
#   (ver evidence-a2.md); 0 targets para la familia en R22.
#   Detalle en hunt-v146-round22/evidence-a2.md.
# RONDA 23 (A2): los 26 sitios crash-(ii) diferidos de R22 (18 NEEDS-REVIEW
#   + 6 demotados por safecheck + 2 por tempcheck). 26 targets de insercion
#   unica (marcador GUARD_R23): 16 con skip a etiqueta existente del
#   epilogo, 10 con etiqueta nueva `loc_<func>_r23_skip` (9 distintas).
#   Cada sufijo auditado a mano y por simulacion (b_analyze26b.py) +
#   chequeo de flujo de registros (b_regcheck.py: 26/26 sin lecturas malas,
#   mr del epilogo nunca reescrito en el span saltado). P20-A2-01 sigue
#   INDETERMINADO (67/67, ver evidence-a2.md §A: 6 angulos nuevos, todos
#   negativos). 7B7E0 (b) REFUTADO: ningun metodo reescribe +8 a 0 (censo
#   de la vtable 0x8204DE18: 40 metodos, 0 stores a +8). D: familia nueva
#   crash-(iii): 59F10 devuelve 0 si su Alloc(56) falla y 107 sitios
#   dereferencian +48 del retorno sin chequeo (0 chequeados) -- retenida
#   para R24 con receta en evidence-a2.md §D.
# RONDA 24 (A2): 73 sitios crash-(iii) guardados (59F10 devuelve 0 si su
#   Alloc(56) falla; 47 derefs directos +48 y 26 pass-this con sufijo
#   auditado) + T1 B1/B2 dentro de sub_82459F10 (holder *(this+0)==0, crash
#   R23-1 al pulsar A en el titulo: 824C5150 -> 7B6D0 -> 59F10, pc +0x80 =
#   F40, no +0x44; la guardia R15 SI cubria la cadena, el agujero era el
#   holder nulo, segundo agujero en la misma cadena). Migracion R24 de las
#   recoveries 5150/52F8 (A2-R24-01): el segundo test leia r4 (basura tras
#   el Alloc) en vez de r3. 34 sitios crash-(iii) DIFERIDOS (sin camino
#   cero verificable o sufijo inseguro) + 6FFB0 (slot escrito solo en la
#   region saltada) + P20-A2-01 sigue INDETERMINADO. 7B6D0:10210 NO es
#   target crash-(iii) (pass-through sin chequeo; lo cubren B1/B2).
#   lazy+52 = this (back-pointer, ctor 596A8), NO el holder: el holder es
#   *(this+0) (correccion del analisis previo a R24).
# RONDA 25 (A2): P20-A2-01 CERRADO (57/57 SIB guardables, 0 diferidos)
#   + 6FFB0 guardable con custom (crash-(iii) completo salvo 34 NO-CHECK):
#   guardias SIB estilo R22 en los 57 sitios fam67 sin SIB (10/67 ya la
#   tenian). Mecanismo: solo fallo de Alloc en un getter hermano aguas
#   arriba (3A728 Alloc(12), 3A7C0, ...), sin crash observado. Cada sitio
#   con su auditoria de sufijo (d_analyze25.py: ON_PATH, veneno desde r31,
#   slots, dtores, r1). 6 sitios necesitaron revision manual (813B8 x2:
#   destroy en bloque que retorna antes de la guardia; 80920: ctor C2A30
#   a 9 lineas; 85128: restore r1 de early-return; 852C0: r4 muerto en
#   8BA00; 7F190: free de puntero heap [r30+0]). 6FFB0 (crash-(iii)
#   NEEDS-MANUAL): GUARDABLE con snippet custom que replica el estado
#   de la region saltada (r31=0, slots 96/100=0); sufijo auditado a mano.
#   34 NO-CHECK, 885A8 y getters hermanos: ver evidence-a2.md R25
#   (clasificados por sitio, con recetas R26).
# RONDA 26 (A2): 34 NO-CHECK crash-(iii) + 885A8 + getters +156 +
#   Simple-B2 (ver evidence-a2.md R26):
#   - 29 NO-CHECK: 23 standard (auditoria d_analyze26.py: veneno {r3},
#     stale con propagacion por `mr`, dtores, free, r1), 4 custom con
#     replica `mr r3,rXX` (devuelven `this`), C9DA8 standard (0 legitimo),
#     C4D70:11183 a DF0 existente (SetState(1), camino de fallo disenado).
#   - 7F4C8 en el callee (entry, etiqueta 5EC existente, epilogo limpio).
#   - getters +156: 3 contenedores sin guardia dominante (C8600/CA8B0/
#     C8770); .184/.98 ya guardados por R15; 5 callees downstream ya
#     comprueban r4==0; getters +136 (3 sitios) ya guardados por R22
#     (verificado: etiquetas y sufijos siguen valiendo).
#   - Simple-B2: el custom B2 de R24 se reemplaza por el test directo
#     sobre r29 (probado SEGURO en R25; corrige el global a 0x82D17744).
#   - Refutaciones R26: la guardia R24 de C4D70 NO cambia el estado
#     (DF0/r31==1 es el camino de fallo del propio binario); el dtor
#     8BA00 no sirve como etiqueta en 6E950/85428 (arg stale a 9DA60);
#     los leaks de slots en el camino de skip son de una sola vez.
# RONDA 27 (A2): 28 sitios crash-(i)/(ii) nuevos (ver evidence-a2.md R27):
#   - 25 arg-+136 59F10: guardia tras la carga `lwz r3,136(rX)` (el ctor
#     deja el lazy en 0 si su Alloc(24) falla; 59F10 leeria [0+4]);
#     14 reutilizan etiqueta R26 de epilogo, 11 crean etiqueta
#     nueva `loc_<func>_r27_skip` (3 compartidas entre hermanos).
#   - 2 arg-+136 getters 3A728 (84348, 82F00): misma premisa +136, el
#     getter leeria [0+20]; 87838 refutado (MT Guard-A domina).
#   - 1 ret-61508 (61A00:10171, 2a llamada): 61508 devuelve 0 y 29538
#     dereferencia [r3+16]/[r3+28]; la 1a llamada ya estaba guardada R22.
#   - 1 custom 691A0: replica `mr r3,r31` (devuelve `this`), salta a la
#     etiqueta R26 existente.
#   - Simple-B2: NO SE TOCA. Refutaciones R27: 62/63 sitios 61508 sin
#     ancla ya tenian Guard-A MT (check r3==0 ANTES de la llamada); los 4 sitios 59F10 sin guardia eran los
#     no-targets de R26; los retornos de getter son seguros aguas abajo
#     (callees SIB comprueban r31==0); P20-A2-01 CERRADO en R25
#     (57/57 SIB guardados; ver evidence-a2.md R25 §1).
# RONDA 28 (A2): 13 sitios crash-(i) nuevos (ver evidence-a2.md R28):
#   - 3 arg-+152 59F10 (5BBF8, 5BE78, 5E538): guardia tras la carga
#     `lwz r3,152(rX)`; saltan a la etiqueta R24 existente del mismo
#     sitio (misma semantica que la guardia R24 de ret).
#   - 1 arg-+172 59F10 (86878): etiqueta R24 no valida (auditoria);
#     salta al epilogo con etiqueta nueva `loc_82486878_r28_skip`.
#   - 9 SIB (contenedor en r30/r28/r26, familia R22/R25): guardia antes
#     de `lwz r3,0(rX)`; SIB1 8 lineas, SIB3 4 lineas; etiqueta nueva
#     compartida por funcion `loc_<func>_sib_skip` (875C0 x2, 7E918 x3).
#   - Simple-B2: NO SE TOCA. Parche al analizador: compare con operandos
#     limpios deja el cr fresco (5E538: 15 falsos positivos stale-cond).
#   - Refutaciones R28: ver evidence-a2.md (MT-DOMINATED, SIB-MISSING
#     resueltos, grupo +156, getters 3A728/3A7C0, 86E78 bypass de bucle).
# RONDA 30 (A2): 16 sitios crash-(i) nuevos, familia GET-CHAIN (ver evidence-a2.md R30):
#   - 13 GET-CHAIN-A (53538 -> 38A80): ret-guard tras la llamada a 53538;
#     salto a la etiqueta EXISTENTE de camino-nulo del bucle (misma
#     semantica que el chequeo del singleton); el epilogo NO se usa
#     (abortaria el bucle entero). 545C0 verificada verbatim.
#   - 2 GET-CHAIN-B (139B0 -> 36630): C8940 con etiqueta nueva en el
#     epilogo-leaf; C9A60 con custom que replica `mr r3,r30` (devuelve
#     `this`) y salta a loc_824C9C18.
#   - 1 59F10-RET (7B6D0): ret-guard tras la llamada a 59F10; custom que
#     replica `mr r3,r31` (devuelve `this`) y salta a la etiqueta nueva
#     en el epilogo-leaf (resuelve el diferido 74328:10343).
#   - Re-run 108 sitios R24/R25: reproduce R28 exacto (86 GUARDABLE /
#     22 NEEDS-MANUAL, 0 cambios de veredicto por funcion). Censo SIB
#     generalizado (80 sitios): 4 sitios 61508 nuevos, los 4 refutados.
#   - Censo de lazy getters: 20 candidatos; 15 sitios de cadena (arriba);
#     C54D0 diferido (falta procedencia del array).
#   - Leccion del analizador: `function_returns_value` (a) no ve el
#     `mr r3,rXX` tras `__restgprlr_` (54EB8 devuelve r31).
#   - Simple-B2: NO SE TOCA.
# RONDA 38 (caza v1.4.6, R36): 6 targets. Veredicto final del binario
#   (R36-BINARY-COMPARE.md): entre R23 y R36 NADA del codigo del juego
#   cambio salvo las guardias R24-R32 (+289, 255 -> 544 marcadores). Las
#   guardias convirtieron el SIGSEGV de R23 (holder nulo en sub_82459F10
#   al pulsar JUGAR) en un bloqueo silencioso: SetState(1) cada frame en
#   sub_824C4D70, el menu nunca se pide. Causa raiz (R36-ROOT-CAUSE-59F10.md):
#   capa 1 (probada) -- el holder NUNCA se crea porque la puerta A del ctor
#   sub_8242EAC8 exige el global 0x82D17754 != 0 y ningun codigo del juego
#   lo escribe (ojo: el comentario del script decia 0x82D17744, esta 0x10
#   mal; el codigo calcula 0x82D17754). Capa 2 (por decidir con observacion)
#   -- el bloqueo esta en una de dos puertas de datos en sub_824C4D70:
#   el campo de sub-estado [[container+160]+4]+12 != 2, o [lazy+48] == 0
#   nunca ligado. Esta ronda NO quita ninguna guardia (sin holder,
#   quitarlas devolveria el SIGSEGV de R23) y NO toca el codigo generado
#   a mano (CI lo regenera): 1 target de arreglo (salto directo a la
#   puerta C del ctor) + 5 de observacion G1 (logs REXLOG_INFO, solo
#   cuando cambia). REGLA SISTEMICA (informe 10.3, desde esta ronda):
#   toda guardia nueva debe LOGUEAR la primera vez que se dispara, nunca
#   silenciosa; un disparo invisible es un fallo imposible de diagnosticar.
#   Desviacion documentada del informe: NO se finge r3 != 0 tras la carga
#   del global (r3 alimenta sub_8242DE20 como `this`: lee [r3+68], cabeza
#   de lista; un r3 falso leeria/escribiria la pagina cero del guest, y
#   sub_82426CF8(0) llamaria a sub_8248D718 con cabeza de lista nula).
#   Se salta directo al bloque Alloc(20) (puerta C); el registro en lista
#   (puertas A/B) se omite porque el objeto lista no existe. El stw
#   r30,80(r1) saltado se re-ejecuta en la puerta C antes de su uso.
# Post-codegen guard pass for the deterministic R14 crash (hunt v1.4.6, ronda 15,
# A2-R15-01). Runs on the GENERATED tree, after tools/localize_fix_col.py and
# before the pack step, like the localize pass (same CLI: a glob of
# childoflight_recomp.*.cpp files).
#
# THE CRASH (two identical runs, deterministic):
#   SIGSEGV, fault 0x100000004 (= 0x100000000 + 4), pc
#   libmain.so+0x1520264 __imp__sub_82459F10+0x44, lr +0x28.
#   x1 = x19 = 0x100000000 exact (2^32); x0/x20 = valid host pointer with MTE tag.
#   The faulting instruction is `ldr w9, [x19, w8]` = PPC_LOAD_U32(ctx.r3.u32 + 4)
#   in sub_82459F10, and base = 0x100000000 is CORRECT (virtual_membase(),
#   xthread.cpp:630; the previous stwu executed fine, the mapping is alive).
#   Conclusion: guest NULL deref -- ctx.r3 == 0 on entry to sub_82459F10.
#   The caller, sub_8247B6D0, passes its r4 as r3; that r4 is *(this+156) of a
#   424-byte screen/state object, loaded by sub_824C5150. The base ctor
#   (sub_824C51C8, via sub_82A619B0) sets +156 = 0, and the ONLY writer of a
#   non-zero value is sub_824C4FD8 (Alloc(60, heap 66) + Ctor sub_8242EAC8),
#   reached only through the vtable init sub_82A61110. In the R14 crash +156
#   is still 0: either the init never ran for this instance before the first
#   update, or the Alloc(60) failed (guest heap exhausted/fragmented on the
#   title -> JUGAR transition). Both sub_824C5150 and sub_824C4B70 use +156
#   WITHOUT a null check; the game's own sibling sub_824C4C00 DOES check
#   +156 == 0 before calling sub_82459F10 (recomp/ppc/ppc_recomp.117.cpp,
#   __imp__sub_824C4C00: `lwz r3,156(r31)` / `cmplwi cr6,r3,0` /
#   `if (cr6.eq) goto loc_824C4C94;` -> return 0).
#
# THE FIX (this script, three sites in the SDK-syntax generated tree):
#   1. sub_824C5150 (childoflight_recomp.90.cpp): after loading r4 = *(this+156),
#      if it is 0, create the sub-object exactly as sub_824C4FD8 would
#      (Alloc(60, 66) via sub_827AE488, then Ctor sub_8242EAC8, store to +156).
#      If the Alloc fails again, skip the block (goto loc_824C5150_skip, just
#      before the epilogue): no crash. CORRECCION RONDA 18 (A2-R18-02):
#      sub_824C5150 is NOT the state-2 per-frame function -- it is the
#      state-3 ONCE-HOOK (vtable offset 48; the state-2 per-frame function
#      is sub_824C4D70 at offset 52). Proven from the XEX static data
#      (derived vtable 0x820D37D0: offset 48 = thunk 0x82A60E88 -> 5150,
#      offset 52 = thunk 0x82A60E90 -> 4D70) and sub_824C6568's source.
#      sub_824C6568 sets the once-flag (byte +52) to 1 BEFORE calling, so
#      the skip re-arms the flag (+52 = 0, r4 is already 0 on that path)
#      and the state machine retries next frame; without the re-arm the
#      one-time init would be lost forever (stall, not crash). The temp
#      at r1+80 is never touched, so its destructor is skipped too -- it
#      was never constructed on this path.
#      CORRECCION DEL COORDINADOR (ronda 15, verificacion): el Alloc/ctor
#      clobberan r3 (r3 es volatil en PPC: el Alloc devuelve el puntero en
#      r3), pero el codigo original llama a sub_8247B6D0 con r3 = el temporal
#      de r1+80. Sin restaurar r3, la guardia pasaria el sub-objeto como
#      `this` a sub_82474328 y las copias temp+4/+8 -> this+164/+168 leerian
#      del sub-objeto. Por eso el snippet restaura r3 = r1+80 al final
#      (no-op cuando +156 ya venia creado: r3 ya era r1+80).
#   2. sub_824C4B70 (childoflight_recomp.46.cpp), the +152 == 4 branch: same
#      recovery after loading r3 = *(this+156); if still 0, goto loc_824C4BE4
#      (the existing "state != 4" path, which calls sub_824C6B20 instead).
#   3. sub_824C52F8 (childoflight_recomp.99.cpp), the state-2 ONCE-HOOK
#      (ronda 19, A2-R19-01): after loading r4 = *(this+156), same
#      recovery; if the Alloc fails again, re-arm the once-flag (byte +51
#      = 0, r4 is already 0 on that path) and goto loc_824C52F8_skip, a NEW
#      label placed BEFORE the two sub_82410310 releases (r1+116, r1+108):
#      the pre-guard bctrl (vtable offset 88 -> sub_82A61000 ->
#      sub_82413FB8) already built two heap strings there (sub_82412398
#      allocates via sub_824C4CB0 -> sub_827AE110), so they must be freed
#      even on the skip path; SetState(2) then runs (state stays 2, as on
#      entry) and sub_824C6568 retries the hook next frame. 52F8 passes
#      +156 to sub_82459F10 through the wrapper sub_82488668 (mr r3,r4; bl
#      59F10, no check) -- the R17 sweep missed it because it only traced
#      DIRECT +156 loads feeding 59F10 calls, not wrapper-mediated ones.
#      No r3 restore is needed here (unlike 5150): the original code sets
#      r3 = r1+80 AFTER the +156 load, so the guard's clobber of r3 is
#      overwritten before the call.
#   A guard on sub_82459F10 ALONE is NOT enough: sub_82413AD8 does
#   r3 = *(r3+48) and sub_82474328 does r3 = *(r31+52) with r31 = the result
#   of sub_82459F10, so a NULL return from there would only move the crash.
#
# RONDA 17 (A2-R17-01 / A2-R17-02): the SAME nullable field (+156 of the same
# screen class) is used WITHOUT a null check in more places. A sweep of the
# generated tree (every `sub_82459F10(ctx, base)` call whose r3 comes from a
# `+ 156)` load) found 9 more sites, all on instances of the same class
# (proven per site in hunt-v146-round17/evidence-a2.md):
#   A2-R17-01 (BLOQUEADOR): sub_824C4D70 (childoflight_recomp.32.cpp), TWO
#   sites, `this` itself (r30 = entry r3, same +160 sub-struct, SetState via
#   sub_824C6A68, thunk sub_82A60E90 adjacent to sub_824C5150's sub_82A60E88).
#   A2-R17-02 (ALTO): seven "table element" sites -- the element is a
#   screen-class instance fetched from a global table (lwzx), passed to
#   sub_824C5FF0 (state == 4 predicate, reads element+152) and, in
#   sub_824C8940/sub_824C8018, to sub_824C4C00 itself:
#     sub_824C8940 (.129.cpp), sub_824C8018 (.86.cpp), sub_824C9A60 (.136.cpp),
#     sub_82A60450 (.184.cpp), sub_824C9DA8 (.128.cpp), sub_82A60C40 (.98.cpp),
#     sub_824C99D8 (.50.cpp).
#   The new snippets are inserted BEFORE the +156 load (mode "before"), not
#   after it like the R15 ones: the element pointer lives in a register that
#   the load itself overwrites (lwz r30,156(r30)) or in volatile r6, so an
#   after-load snippet could not store to element+156 anymore. Before-load,
#   the snippet checks the memory value, creates the sub-object, and re-tests
#   the memory value before letting the original load run. Three variants:
#     V1: the base register is non-volatile (r29/r30: sub_824C4D70,
#         sub_824C8940, sub_824C8018, sub_824C9A60, sub_82A60450) -- it
#         survives Alloc/Ctor, so the store and the re-test use it directly.
#     V2: the base is volatile r6 and the value register (r27/r28) is a
#         non-volatile that is dead at the insertion point (the load below
#         overwrites it): stash the element pointer there, restore r6 after
#         (sub_824C9DA8, sub_82A60C40).
#     V3: the base is volatile r6 and the value register is volatile r3
#         (sub_824C99D8): stash the element pointer in r1+80, proven free in
#         that frame (no other r1+80 use in the function; callees only use
#         memory below r1), restore r6 from the slot after the calls.
#   Skip targets are EXISTING labels only (no new label is created for the
#   R17 sites): the epilogue of each function, or the existing "not ready"
#   path (sub_824C4D70 -> loc_824C4DF0, i.e. SetState(1), mirroring the
#   13AD8-returns-0 failure path; sub_824C9DA8 -> loc_824C9FA0, the state!=4
#   epilogue). The script verifies each skip label exists inside the target
#   function and fails closed if it does not.
#   Liveness (verified per site against the generated code): the snippets
#   only clobber volatiles (r3, r4, lr; the Alloc trampoline also r5/r6/r10
#   and the Ctor r3-r6), which are dead across the following call by the PPC
#   ABI; the Ctor writes no FP registers; non-volatiles (r27-r31, r1) survive
#   the calls via the callees' save/rest pairs. The only volatile read
#   between each insertion point and the guarded call is the load itself,
#   whose base register the snippet preserves or restores.
#   NOT covered (deliberately): the second and third +156 uses in
#   sub_824C4C00 are dominated by its first, checked use -- no intervening
#   write to +156 exists between them, and the intervening calls take the
#   sub-object (not the screen object) as `this`. The REX_CALL_INDIRECT_FUNC
#   sites whose r3 comes from a +156 load in the 822xxxxx/82Cxxxxx ranges
#   belong to other classes; their +156 nullability was not proven.
#
# RONDA 17 (A2-R17-04): atomicity. The script used to write each file as
# soon as it was transformed, so a failure on a later file (e.g. a corrupt
# anchor) left the earlier files already guarded and the tree mixed. The
# run still failed closed (exit 1, nothing ships), but the local tree needed
# a manual re-run to converge. Now guard_file() returns the new text and
# main() writes files only after EVERY file transformed cleanly AND every
# target was found -- a failed run modifies zero files.
#
# WHY A POST-GEN SCRIPT, NOT A STAGED EDIT OF THE GENERATED FILES:
#   The APK job unpacks a FRESH codegen tree (port-src.zip) over
#   autoports/<project>/port/ on every run (workflow, job 2 "Unpack port"),
#   so an edit to the generated files in the repo would be silently wiped
#   by the next recompile. This script is the durable vehicle; the staged
#   copies of childoflight_recomp.90.cpp / .46.cpp next to it are the
#   REFERENCE outputs the script must produce (verify with diff -u).
#
# SAFETY NOTES (all verified against the SDK-syntax generated tree):
#   - sub_827AE488 is already declared in childoflight_funcs.90.h:299 and
#     .46.h:343 and called 24x / 7x in those files. sub_8242EAC8 is NOT
#     declared there (only in childoflight_funcs.23.h:181), so the script
#     adds DECLARE_REX_FUNC(sub_8242EAC8); after the #include line of each
#     target file (same macro the funcs headers use).
#   - The recovery sequence is copied verbatim from sub_824C4FD8
#     (childoflight_recomp.23.cpp, li r4,66 / li r3,60 / bl 0x827ae488 /
#     cmplwi / bl 0x8242eac8 / stw r3,156(r31)); that function keeps ctx.r31
#     live across both calls, exactly as this guard does. sub_8242EAC8 ends
#     with __restgprlr_29(ctx, base); return; so ctx.r29-r31/lr survive it.
#   - sub_8242EAC8 is NOT a plain zero-fill: after zeroing offsets 0..56 it
#     conditionally registers the object (global at 0x82CEF754, calls
#     sub_8242DE20 / sub_82426CF8). That is why the guard calls the real ctor
#     instead of hand-rolling a memset.
#   - No logging is added: the generated PCH does not include <cstdio>, and
#     the observable outcome (game proceeds past JUGAR vs. stalls with no
#     crash) is itself the diagnostic. (Ronda 18, A2-R18-02: the stall, if
#     the heap never recovers, is the state-3 once-hook retrying every
#     frame, not "state 2" as this note used to say.) If it stalls, the
#     next step is guest-heap instrumentation, not a bigger guard.
#   - (Ronda 19, A2-R19-01.) sub_827AE488 is also declared in
#     childoflight_funcs.99.h:251; sub_8242EAC8 is declared in none of the
#     target files, so the script's DECLARE insertion covers .99.cpp too.
#     The 52F8 skip does NOT go to the epilogue: it lands before the two
#     sub_82410310 releases so the heap strings built by the pre-guard
#     bctrl are freed on the skip path; SetState(2) then runs (state stays
#     2, its entry value) with the once-flag +51 re-armed. LIMIT: under a
#     persistent heap exhaustion (H1) the pre-guard bctrl itself can fail
#     first -- its string ctor sub_82412398 allocates via sub_824C4CB0 ->
#     sub_827AE110 (same heap family) and stores to the result with NO null
#     check, so a failed small alloc faults at guest 0 (0x100000000) BEFORE
#     the guard point. This guard fixes the +156 path whenever those small
#     allocs succeed; it cannot cover a failure inside the bctrl.
#   - Idempotent: files already carrying the GUARD_R15_A2-R15-01 marker are
#     skipped. Any target function or anchor that does not match EXACTLY
#     fails the run (exit 1) instead of shipping unguarded code.
#   - (Ronda 17.) sub_827AE488 is also declared in the funcs headers of all
#     eight new target files (childoflight_funcs.32/.129/.86/.136/.184/.128/
#     .98/.50.h, one DECLARE each); sub_8242EAC8 is declared in none of them
#     and called in none of them yet, so the script's DECLARE insertion
#     covers all eight. The per-file tripwire counts in the workflow and in
#     the FULL script were extended accordingly (see below).
#
# Usage (CI, pwsh, after the localize step):
#   $gen = "$env:REXAUTO_WORK\${{ env.REX_PROJECT }}\port\generated\default"
#   python "$env:GITHUB_WORKSPACE\tools\guard_r15_col.py" "$gen\childoflight_recomp.*.cpp"
#   exit $LASTEXITCODE
# Local check: python3 tools/guard_r15_col.py --dry-run <glob>

import glob
import os
import re
import sys

MARKER = "GUARD_R15_A2-R15-01"

# --- recovery snippet for sub_824C5150 (r4 = *(this+156), this = ctx.r31) ---
RECOVERY_5150 = """\t// %s: +156 es el sub-objeto creado por sub_824C4FD8 (Alloc(60, heap 66)
\t// + Ctor sub_8242EAC8); el ctor base pone +156 = 0 y solo sub_824C4FD8 lo
\t// llena. En el crash de R14 llega a 0 (init no corrio o el Alloc fallo)
\t// y sub_8247B6D0 lo pasa como `this` a sub_82459F10, que lee [r3+4] ->
\t// SIGSEGV en base+4. Si falta, se crea aqui como haria el init; si el
\t// Alloc vuelve a fallar se salta el bloque (sin crash). OJO (ronda 18,
\t// A2-R18-02): sub_824C5150 NO es la funcion por frame del estado 2 --
\t// es el once-hook del estado 3 (vtable offset 48; el per-frame del
\t// estado 2 es sub_824C4D70, offset 52). sub_824C6568 pone el flag once
\t// (+52) a 1 ANTES de llamar, asi que el salto rearma el flag (+52 = 0)
\t// y el proximo frame lo reintenta; sin el rearmado el init se perderia
\t// para siempre. Idioma propio del juego:
\t// sub_824C4C00 chequea +156 == 0 antes de llamar a sub_82459F10.
\tif (ctx.r4.u32 == 0) {
\t\tctx.r3.s64 = 60;
\t\tctx.r4.s64 = 66;
\t\tctx.lr = 0x824C516C;
\t\tsub_827AE488(ctx, base);
\t\tif (ctx.r3.u32 != 0) {
\t\t\tctx.lr = 0x824C516C;
\t\t\tsub_8242EAC8(ctx, base);
\t\t\tREX_STORE_U32(ctx.r31.u32 + 156, ctx.r3.u32);
\t\t\tctx.r4.u64 = ctx.r3.u64;
\t\t}
\t}
\tif (ctx.r4.u32 == 0) {
\t\t// A2-R18-02: rearmar el once-hook del estado 3 (byte +52 a 0) para
\t\t// que sub_824C6568 vuelva a llamar a sub_824C5150 el proximo frame.
\t\t// r4 ya es 0 en esta rama (es la condicion del salto) y r31 sigue
\t\t// siendo `this`; el epilogo no lee r4. Solo dos sitios escriben
\t\t// este flag: el ctor sub_824C6980 (= 0) y sub_824C6568 (= 1).
\t\tREX_STORE_U8(ctx.r31.u32 + 52, ctx.r4.u8);
\t\tgoto loc_824C5150_skip;
\t}
\t// %s (coord.): r3 es volatil y el Alloc/ctor lo clobberan (devuelven el
\t// puntero en r3); el codigo original llama a sub_8247B6D0 con r3 = el
\t// temporal de r1+80. Restaurarlo aqui (no-op si +156 ya venia creado).
\tctx.r3.s64 = ctx.r1.s64 + 80;
""" % (MARKER, MARKER)

# --- R24 text of the 5150 recovery (A2-R24-01) ---
# Same as RECOVERY_5150 except the second test reads r3, not r4 (r4 is
# garbage after the Alloc call: 27AE488 clobbers it). The old text stays
# above for the migration (old-list).
RECOVERY_5150_R24 = """\t// %s: +156 es el sub-objeto creado por sub_824C4FD8 (Alloc(60, heap 66)
\t// + Ctor sub_8242EAC8); el ctor base pone +156 = 0 y solo sub_824C4FD8 lo
\t// llena. En el crash de R14 llega a 0 (init no corrio o el Alloc fallo)
\t// y sub_8247B6D0 lo pasa como `this` a sub_82459F10, que lee [r3+4] ->
\t// SIGSEGV en base+4. Si falta, se crea aqui como haria el init; si el
\t// Alloc vuelve a fallar se salta el bloque (sin crash). OJO (ronda 18,
\t// A2-R18-02): sub_824C5150 NO es la funcion por frame del estado 2 --
\t// es el once-hook del estado 3 (vtable offset 48; el per-frame del
\t// estado 2 es sub_824C4D70, offset 52). sub_824C6568 pone el flag once
\t// (+52) a 1 ANTES de llamar, asi que el salto rearma el flag (+52 = 0)
\t// y el proximo frame lo reintenta; sin el rearmado el init se perderia
\t// para siempre. Idioma propio del juego:
\t// sub_824C4C00 chequea +156 == 0 antes de llamar a sub_82459F10.
\tif (ctx.r4.u32 == 0) {
\t\tctx.r3.s64 = 60;
\t\tctx.r4.s64 = 66;
\t\tctx.lr = 0x824C516C;
\t\tsub_827AE488(ctx, base);
\t\tif (ctx.r3.u32 != 0) {
\t\t\tctx.lr = 0x824C516C;
\t\t\tsub_8242EAC8(ctx, base);
\t\t\tREX_STORE_U32(ctx.r31.u32 + 156, ctx.r3.u32);
\t\t\tctx.r4.u64 = ctx.r3.u64;
\t\t}
\t}
\tif (ctx.r3.u32 == 0) {
\t\t// A2-R24-01: r4 es basura tras el Alloc/ctor (27AE488 lo clobbera: mr r5,r4; li r4,16); el segundo test debe leer r3 (0 solo si el Alloc fallo; r1+80 si +156 ya existia; el objeto si se creo). El rearmado escribe r3.u8 (= 0 en esta rama).
\t\t// A2-R18-02: rearmar el once-hook del estado 3 (byte +52 a 0) para
\t\t// que sub_824C6568 vuelva a llamar a sub_824C5150 el proximo frame.
\t\t// r3 ya es 0 en esta rama (es la condicion del salto) y r31 sigue
\t\t// siendo `this`; el epilogo no lee r4. Solo dos sitios escriben
\t\t// este flag: el ctor sub_824C6980 (= 0) y sub_824C6568 (= 1).
\t\tREX_STORE_U8(ctx.r31.u32 + 52, ctx.r3.u8);
\t\tgoto loc_824C5150_skip;
\t}
\t// %s (coord.): r3 es volatil y el Alloc/ctor lo clobberan (devuelven el
\t// puntero en r3); el codigo original llama a sub_8247B6D0 con r3 = el
\t// temporal de r1+80. Restaurarlo aqui (no-op si +156 ya venia creado).
\tctx.r3.s64 = ctx.r1.s64 + 80;
""" % (MARKER, MARKER)

# --- R17 text of the 5150 recovery, verbatim (ronda 18, A2-R18-04) ---
# The migration below replaces this text with RECOVERY_5150 above when it
# finds it in a file guarded by the R17 script. Do not edit either literal
# without updating the other side of the migration.
RECOVERY_5150_R17 = """\t// %s: +156 es el sub-objeto creado por sub_824C4FD8 (Alloc(60, heap 66)
\t// + Ctor sub_8242EAC8); el ctor base pone +156 = 0 y solo sub_824C4FD8 lo
\t// llena. En el crash de R14 llega a 0 (init no corrio o el Alloc fallo)
\t// y sub_8247B6D0 lo pasa como `this` a sub_82459F10, que lee [r3+4] ->
\t// SIGSEGV en base+4. Si falta, se crea aqui como haria el init; si el
\t// Alloc vuelve a fallar se salta el bloque (sin crash, estado queda en 2
\t// y se reintenta el proximo frame). Idioma propio del juego:
\t// sub_824C4C00 chequea +156 == 0 antes de llamar a sub_82459F10.
\tif (ctx.r4.u32 == 0) {
\t\tctx.r3.s64 = 60;
\t\tctx.r4.s64 = 66;
\t\tctx.lr = 0x824C516C;
\t\tsub_827AE488(ctx, base);
\t\tif (ctx.r3.u32 != 0) {
\t\t\tctx.lr = 0x824C516C;
\t\t\tsub_8242EAC8(ctx, base);
\t\t\tREX_STORE_U32(ctx.r31.u32 + 156, ctx.r3.u32);
\t\t\tctx.r4.u64 = ctx.r3.u64;
\t\t}
\t}
\tif (ctx.r4.u32 == 0) goto loc_824C5150_skip;
\t// %s (coord.): r3 es volatil y el Alloc/ctor lo clobberan (devuelven el
\t// puntero en r3); el codigo original llama a sub_8247B6D0 con r3 = el
\t// temporal de r1+80. Restaurarlo aqui (no-op si +156 ya venia creado).
\tctx.r3.s64 = ctx.r1.s64 + 80;
""" % (MARKER, MARKER)

# --- recovery snippet for sub_824C4B70 (r3 = *(this+156), this = ctx.r31) ---
RECOVERY_4B70 = """\t// %s: +156 es el sub-objeto creado por sub_824C4FD8 (Alloc(60, heap 66)
\t// + Ctor sub_8242EAC8); en el crash de R14 llega a 0 y esta rama lo pasa
\t// sin chequeo a sub_82459F10, que lee [r3+4] -> SIGSEGV en base+4. Si
\t// falta, se crea aqui como haria el init; si el Alloc vuelve a fallar
\t// se sigue por loc_824C4BE4 (la ruta de estado != 4, sin crash).
\tif (ctx.r3.u32 == 0) {
\t\tctx.r3.s64 = 60;
\t\tctx.r4.s64 = 66;
\t\tctx.lr = 0x824C4B98;
\t\tsub_827AE488(ctx, base);
\t\tif (ctx.r3.u32 != 0) {
\t\t\tctx.lr = 0x824C4B98;
\t\t\tsub_8242EAC8(ctx, base);
\t\t\tREX_STORE_U32(ctx.r31.u32 + 156, ctx.r3.u32);
\t\t}
\t}
\tif (ctx.r3.u32 == 0) goto loc_824C4BE4;
""" % MARKER

# --- recovery snippet for sub_824C52F8 (r4 = *(this+156), this = ctx.r31) ---
# Ronda 19 (A2-R19-01): the state-2 once-hook (vtable offset 44). Mirrors
# RECOVERY_5150, with two differences: (1) no r3 restore -- the original
# code sets r3 = r1+80 AFTER the +156 load, so the Alloc/Ctor clobber of r3
# is overwritten before the sub_82488668 call; (2) the skip label is NOT
# the epilogue: it sits BEFORE the two sub_82410310 releases, because the
# pre-guard bctrl already allocated two heap strings at r1+108/r1+116 and
# they must be freed even when the block is skipped (else one leak of two
# strings per failed retry-frame while the heap stays exhausted).
# SetState(2) still runs after the releases: the state stays 2 (its entry
# value) and the re-armed flag (+51 = 0) makes sub_824C6568 retry the hook
# next frame, exactly as 5150's skip leaves state 3 with +52 re-armed.
RECOVERY_52F8 = """\t// %s: +156 es el sub-objeto creado por sub_824C4FD8 (Alloc(60, heap 66)
\t// + Ctor sub_8242EAC8); el ctor base pone +156 = 0 y solo sub_824C4FD8 lo
\t// llena. En el crash de R14 llega a 0 (init no corrio o el Alloc fallo)
\t// y sub_82488668 lo pasa como `this` a sub_82459F10, que lee [r3+4] ->
\t// SIGSEGV en base+4 (el mismo crash que en sub_824C5150, por el otro
\t// once-hook). Si falta, se crea aqui como haria el init; si el Alloc
\t// vuelve a fallar se salta el bloque (sin crash). OJO (ronda 19,
\t// A2-R19-01): sub_824C52F8 es el once-hook del estado 2 (vtable offset
\t// 44; el per-frame del estado 2 es sub_824C4D70, offset 52).
\t// sub_824C6568 pone el flag once (+51) a 1 ANTES de llamar, asi que el
\t// salto rearma el flag (+51 = 0) y el proximo frame lo reintenta; sin
\t// el rearmado el init se perderia para siempre. El salto cae ANTES de
\t// las dos liberaciones sub_82410310 (r1+116 y r1+108): el bctrl previo
\t// (vtable offset 88 -> sub_82A61000 -> sub_82413FB8) ya construyo esas
\t// dos cadenas en el heap y hay que liberarlas aunque el bloque se
\t// salte; despues corre SetState(2) (el estado queda en 2, como a la
\t// entrada) y el epilogo. Idioma propio del juego: sub_824C4C00 chequea
\t// +156 == 0 antes de llamar a sub_82459F10.
\tif (ctx.r4.u32 == 0) {
\t\tctx.r3.s64 = 60;
\t\tctx.r4.s64 = 66;
\t\tctx.lr = 0x824C5330;
\t\tsub_827AE488(ctx, base);
\t\tif (ctx.r3.u32 != 0) {
\t\t\tctx.lr = 0x824C5330;
\t\t\tsub_8242EAC8(ctx, base);
\t\t\tREX_STORE_U32(ctx.r31.u32 + 156, ctx.r3.u32);
\t\t\tctx.r4.u64 = ctx.r3.u64;
\t\t}
\t}
\tif (ctx.r4.u32 == 0) {
\t\t// A2-R19-01: rearmar el once-hook del estado 2 (byte +51 a 0) para
\t\t// que sub_824C6568 vuelva a llamar a sub_824C52F8 el proximo frame.
\t\t// r4 ya es 0 en esta rama (es la condicion del salto) y r31 sigue
\t\t// siendo `this`; el salto cae antes de las liberaciones 810310, que
\t\t// leen solo r1+116/r1+108 (construidos por el bctrl previo), y de
\t\t// SetState(2). Solo dos sitios escriben este flag en esta clase:
\t\t// el ctor sub_824C6980 (= 0) y sub_824C6568 (= 1).
\t\tREX_STORE_U8(ctx.r31.u32 + 51, ctx.r4.u8);
\t\tgoto loc_824C52F8_skip;
\t}
""" % MARKER

# --- R24 text of the 52F8 recovery (A2-R24-01) ---
# Same as RECOVERY_52F8 except the second test reads r3, not r4 (r4 is
# garbage after the Alloc call: 27AE488 clobbers it). The old text stays
# above for the migration (old-list).
RECOVERY_52F8_R24 = """\t// %s: +156 es el sub-objeto creado por sub_824C4FD8 (Alloc(60, heap 66)
\t// + Ctor sub_8242EAC8); el ctor base pone +156 = 0 y solo sub_824C4FD8 lo
\t// llena. En el crash de R14 llega a 0 (init no corrio o el Alloc fallo)
\t// y sub_82488668 lo pasa como `this` a sub_82459F10, que lee [r3+4] ->
\t// SIGSEGV en base+4 (el mismo crash que en sub_824C5150, por el otro
\t// once-hook). Si falta, se crea aqui como haria el init; si el Alloc
\t// vuelve a fallar se salta el bloque (sin crash). OJO (ronda 19,
\t// A2-R19-01): sub_824C52F8 es el once-hook del estado 2 (vtable offset
\t// 44; el per-frame del estado 2 es sub_824C4D70, offset 52).
\t// sub_824C6568 pone el flag once (+51) a 1 ANTES de llamar, asi que el
\t// salto rearma el flag (+51 = 0) y el proximo frame lo reintenta; sin
\t// el rearmado el init se perderia para siempre. El salto cae ANTES de
\t// las dos liberaciones sub_82410310 (r1+116 y r1+108): el bctrl previo
\t// (vtable offset 88 -> sub_82A61000 -> sub_82413FB8) ya construyo esas
\t// dos cadenas en el heap y hay que liberarlas aunque el bloque se
\t// salte; despues corre SetState(2) (el estado queda en 2, como a la
\t// entrada) y el epilogo. Idioma propio del juego: sub_824C4C00 chequea
\t// +156 == 0 antes de llamar a sub_82459F10.
\tif (ctx.r4.u32 == 0) {
\t\tctx.r3.s64 = 60;
\t\tctx.r4.s64 = 66;
\t\tctx.lr = 0x824C5330;
\t\tsub_827AE488(ctx, base);
\t\tif (ctx.r3.u32 != 0) {
\t\t\tctx.lr = 0x824C5330;
\t\t\tsub_8242EAC8(ctx, base);
\t\t\tREX_STORE_U32(ctx.r31.u32 + 156, ctx.r3.u32);
\t\t\tctx.r4.u64 = ctx.r3.u64;
\t\t}
\t}
\tif (ctx.r3.u32 == 0) {
\t\t// A2-R24-01: r4 es basura tras el Alloc/ctor (27AE488 lo clobbera: mr r5,r4; li r4,16); el segundo test debe leer r3 (0 solo si el Alloc fallo; r1+80 si +156 ya existia; el objeto si se creo). El rearmado escribe r3.u8 (= 0 en esta rama).
\t\t// A2-R19-01: rearmar el once-hook del estado 2 (byte +51 a 0) para
\t\t// que sub_824C6568 vuelva a llamar a sub_824C52F8 el proximo frame.
\t\t// r3 ya es 0 en esta rama (es la condicion del salto) y r31 sigue
\t\t// siendo `this`; el salto cae antes de las liberaciones 810310, que
\t\t// leen solo r1+116/r1+108 (construidos por el bctrl previo), y de
\t\t// SetState(2). Solo dos sitios escriben este flag en esta clase:
\t\t// el ctor sub_824C6980 (= 0) y sub_824C6568 (= 1).
\t\tREX_STORE_U8(ctx.r31.u32 + 51, ctx.r3.u8);
\t\tgoto loc_824C52F8_skip;
\t}
""" % MARKER

# --- recovery snippets inserted BEFORE the +156 load (ronda 17) ---
# Templates use %(name)s placeholders (braces stay literal, like above).
# `lr` is the address of the guarded `bl 0x82459f10` (same convention as the
# R15 snippets: ctx.lr is only a cookie for the callee's save/restore).
# `skip` is an EXISTING label of the target function (verified by guard_file).
_RECOVERY_BEFORE_V1 = """\t// %(marker)s: +156 es el sub-objeto creado por sub_824C4FD8 (Alloc(60, heap 66)
\t// + Ctor sub_8242EAC8); el ctor base (sub_824C51C8) pone +156 = 0 y solo
\t// sub_824C4FD8 lo llena. Si llega a 0 (init no corrio o el Alloc fallo),
\t// sub_82459F10 lee [r3+4] -> SIGSEGV en base+4 (el crash de R14). Se
\t// crea aqui ANTES de la carga, como haria el init; si el Alloc vuelve
\t// a fallar se salta a %(skip)s (sin crash, se reintenta el proximo frame).
\t// %(base)s es no volatil: sobrevive al Alloc/ctor (que solo clobberan
\t// volatiles), asi que la carga de abajo lee el valor ya creado.
\tif (ctx.%(base)s.u32 != 0 && REX_LOAD_U32(ctx.%(base)s.u32 + 156) == 0) {
\t\tctx.r3.s64 = 60;
\t\tctx.r4.s64 = 66;
\t\tctx.lr = %(lr)s;
\t\tsub_827AE488(ctx, base);
\t\tif (ctx.r3.u32 != 0) {
\t\t\tctx.lr = %(lr)s;
\t\t\tsub_8242EAC8(ctx, base);
\t\t\tREX_STORE_U32(ctx.%(base)s.u32 + 156, ctx.r3.u32);
\t\t}
\t\tif (REX_LOAD_U32(ctx.%(base)s.u32 + 156) == 0) goto %(skip)s;
\t}
"""

_RECOVERY_BEFORE_V2 = """\t// %(marker)s: +156 es el sub-objeto creado por sub_824C4FD8 (Alloc(60, heap 66)
\t// + Ctor sub_8242EAC8); el ctor base (sub_824C51C8) pone +156 = 0 y solo
\t// sub_824C4FD8 lo llena. Si llega a 0 (init no corrio o el Alloc fallo),
\t// sub_82459F10 lee [r3+4] -> SIGSEGV en base+4 (el crash de R14). Se
\t// crea aqui ANTES de la carga, como haria el init; si el Alloc vuelve
\t// a fallar se salta a %(skip)s (sin crash, se reintenta el proximo frame).
\t// r6 es volatil: el Alloc/ctor lo clobberan, asi que el puntero del
\t// elemento se guarda en %(stash)s (no volatil, muerto aqui: la carga de
\t// abajo lo sobrescribe) y se restaura r6 despues, para la carga.
\tctx.%(stash)s.u64 = ctx.r6.u64;
\tif (ctx.%(stash)s.u32 != 0 && REX_LOAD_U32(ctx.%(stash)s.u32 + 156) == 0) {
\t\tctx.r3.s64 = 60;
\t\tctx.r4.s64 = 66;
\t\tctx.lr = %(lr)s;
\t\tsub_827AE488(ctx, base);
\t\tif (ctx.r3.u32 != 0) {
\t\t\tctx.lr = %(lr)s;
\t\t\tsub_8242EAC8(ctx, base);
\t\t\tREX_STORE_U32(ctx.%(stash)s.u32 + 156, ctx.r3.u32);
\t\t}
\t\tif (REX_LOAD_U32(ctx.%(stash)s.u32 + 156) == 0) goto %(skip)s;
\t}
\tctx.r6.u64 = ctx.%(stash)s.u64;
"""

_RECOVERY_BEFORE_V3 = """\t// %(marker)s: +156 es el sub-objeto creado por sub_824C4FD8 (Alloc(60, heap 66)
\t// + Ctor sub_8242EAC8); el ctor base (sub_824C51C8) pone +156 = 0 y solo
\t// sub_824C4FD8 lo llena. Si llega a 0 (init no corrio o el Alloc fallo),
\t// sub_82459F10 lee [r3+4] -> SIGSEGV en base+4 (el crash de R14). Se
\t// crea aqui ANTES de la carga, como haria el init; si el Alloc vuelve
\t// a fallar se salta a %(skip)s (sin crash, se reintenta el proximo frame).
\t// r6 es volatil: el Alloc/ctor lo clobberan, asi que el puntero del
\t// elemento se guarda en r1+%(slot)d (libre en este frame: sub_824C99D8 no
\t// usa ningun temporal en r1+0..95 salvo los saves de -8/-16) y se
\t// restaura r6 despues, para la carga.
\tREX_STORE_U32(ctx.r1.u32 + %(slot)d, ctx.r6.u32);
\tif (ctx.r6.u32 != 0 && REX_LOAD_U32(ctx.r6.u32 + 156) == 0) {
\t\tctx.r3.s64 = 60;
\t\tctx.r4.s64 = 66;
\t\tctx.lr = %(lr)s;
\t\tsub_827AE488(ctx, base);
\t\tif (ctx.r3.u32 != 0) {
\t\t\tctx.lr = %(lr)s;
\t\t\tsub_8242EAC8(ctx, base);
\t\t\tctx.r6.u64 = REX_LOAD_U32(ctx.r1.u32 + %(slot)d);
\t\t\tREX_STORE_U32(ctx.r6.u32 + 156, ctx.r3.u32);
\t\t}
\t\tctx.r6.u64 = REX_LOAD_U32(ctx.r1.u32 + %(slot)d);
\t\tif (REX_LOAD_U32(ctx.r6.u32 + 156) == 0) goto %(skip)s;
\t}
"""


def _before_v1(base, lr, skip):
    return _RECOVERY_BEFORE_V1 % {
        "marker": MARKER, "base": base, "lr": lr, "skip": skip}


def _before_v2(stash, lr, skip):
    return _RECOVERY_BEFORE_V2 % {
        "marker": MARKER, "stash": stash, "lr": lr, "skip": skip}


def _before_v3(slot, lr, skip):
    return _RECOVERY_BEFORE_V3 % {
        "marker": MARKER, "slot": slot, "lr": lr, "skip": skip}


# --- per-target spec: function, anchors, insertion, label ---
# mode "after": insert the recovery after anchor line
#   `insert_after_anchor_line` (R15 sites, unchanged).
# mode "before": insert the recovery before the anchor's first line (R17
#   sites); the anchor starts at the `// lwz ...` comment of the +156 load.
#   `skip_label` is an EXISTING label of the function that the recovery
#   jumps to when the Alloc fails again (guard_file verifies it exists).
# A target may carry several anchors (sub_824C4D70 has two identical loads,
#   disambiguated by the call that follows each one).
TARGETS = {
    "sub_824C5150": {
        "file_hint": "childoflight_recomp.90.cpp",
        "mode": "after",
        # Anchor: the load of +156 and the call that follows it.
        "anchors": [(
            "\t// lwz r4,156(r31)\n"
            "\tctx.r4.u64 = REX_LOAD_U32(ctx.r31.u32 + 156);\n"
            "\t// bl 0x8247b6d0\n"
        )],
        "insert_after_anchor_line": 2,  # after the REX_LOAD_U32 line
        "recovery": RECOVERY_5150_R24,
        # Label anchor: the epilogue of this function only (824C6A68 called
        # once here); the skip label goes right before `// addi r1,r1,128`.
        "label_anchor": (
            "\tsub_824C6A68(ctx, base);\n"
            "\t// addi r1,r1,128\n"
        ),
        "label": "loc_824C5150_skip:\n",
        "skip_label": None,
    },
    "sub_824C4B70": {
        "file_hint": "childoflight_recomp.46.cpp",
        "mode": "after",
        "anchors": [(
            "\t// lwz r3,156(r3)\n"
            "\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 156);\n"
            "\t// bl 0x82459f10\n"
        )],
        "insert_after_anchor_line": 2,
        "recovery": RECOVERY_4B70,
        "label_anchor": None,  # reuses the existing loc_824C4BE4 label
        "label": None,
        "skip_label": None,
    },
    # --- ronda 19: A2-R19-01, state-2 once-hook (same class, wrapper path) ---
    # Found by tracing 59F10 calls through wrappers (r3 = r4 parameters):
    # sub_82488668 does `mr r3,r4; bl 59F10`, and its only caller is 52F8
    # with r4 = *(this+156). The R17 sweep missed it: it only traced DIRECT
    # +156 loads feeding 59F10 calls. The other r3=r4 wrappers (67C10,
    # 67938, 62B88, 67048, 65098, 66948, 67508, 62A88, 65AD8) take *(r30+136)
    # or *(r30+148) from OTHER classes -- same shape, no proof of
    # nullability, not guarded (see hunt-v146-round19/evidence-a2.md).
    "sub_824C52F8": {
        "file_hint": "childoflight_recomp.99.cpp",
        "mode": "after",
        # Anchor: the load of +156 only (2 lines). Unlike 5150, the
        # `// bl 0x82488668` comment does NOT follow the load directly:
        # the original code sets r3 = r1+80 between them, so a 3-line
        # anchor would never match. The recovery needs no r3 restore for
        # the same reason (see RECOVERY_52F8).
        "anchors": [(
            "\t// lwz r4,156(r31)\n"
            "\tctx.r4.u64 = REX_LOAD_U32(ctx.r31.u32 + 156);\n"
        )],
        "insert_after_anchor_line": 2,  # after the REX_LOAD_U32 line
        "recovery": RECOVERY_52F8_R24,
        # Label anchor: the skip label goes BEFORE the first sub_82410310
        # release (not at the epilogue): the pre-guard bctrl already
        # allocated two heap strings at r1+108/r1+116 and they must be
        # freed even on the skip path; SetState(2) then runs (state stays
        # 2) and the epilogue follows. The label is inserted after the
        # `sub_8248BA00(ctx, base);` line, i.e. before `// addi r3,r1,116`.
        "label_anchor": (
            "\tsub_8248BA00(ctx, base);\n"
            "\t// addi r3,r1,116\n"
        ),
        "label": "loc_824C52F8_skip:\n",
        "skip_label": None,
    },
    # --- ronda 17: A2-R17-01, same `this` (r30 = entry r3), two sites ---
    "sub_824C4D70": {
        "file_hint": "childoflight_recomp.32.cpp",
        "mode": "before",
        "anchors": [
            (
                "\t// lwz r3,156(r30)\n"
                "\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 156);\n"
                "\t// bl 0x82459f10\n"
                "\tctx.lr = 0x824C4DC0;\n"
                "\tsub_82459F10(ctx, base);\n"
                "\t// bl 0x82413ad8\n"
            ),
            (
                "\t// lwz r3,156(r30)\n"
                "\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 156);\n"
                "\t// bl 0x82459f10\n"
                "\tctx.lr = 0x824C4DD8;\n"
                "\tsub_82459F10(ctx, base);\n"
                "\t// bl 0x8240dba0\n"
            ),
        ],
        # Site 1 skips to the SetState(1) path (r31 is 1 at both sites;
        # mirrors the existing 13AD8-returns-0 failure path at loc_824C4DF0).
        "recovery": None,  # per-anchor below (different lr per site)
        "recoveries": [
            _before_v1("r30", "0x824C4DC0", "loc_824C4DF0"),
            _before_v1("r30", "0x824C4DD8", "loc_824C4DF0"),
        ],
        "label_anchor": None,
        "label": None,
        "skip_label": "loc_824C4DF0",
    },
    # --- ronda 17: A2-R17-02, table-element sites (one anchor each) ---
    "sub_824C8940": {
        "file_hint": "childoflight_recomp.129.cpp",
        "mode": "before",
        "anchors": [(
            "\t// lwz r30,156(r30)\n"
            "\tctx.r30.u64 = REX_LOAD_U32(ctx.r30.u32 + 156);\n"
            "\t// mr r3,r30\n"
        )],
        "recovery": _before_v1("r30", "0x824C89D0", "loc_824C8A8C"),
        "label_anchor": None,
        "label": None,
        "skip_label": "loc_824C8A8C",  # epilogue (the 8A54 join needs r8/r10)
    },
    "sub_824C8018": {
        "file_hint": "childoflight_recomp.86.cpp",
        "mode": "before",
        "anchors": [(
            "\t// lwz r30,156(r30)\n"
            "\tctx.r30.u64 = REX_LOAD_U32(ctx.r30.u32 + 156);\n"
            "\t// mr r3,r30\n"
        )],
        "recovery": _before_v1("r30", "0x824C80A8", "loc_824C8204"),
        "label_anchor": None,
        "label": None,
        "skip_label": "loc_824C8204",  # epilogue
    },
    "sub_824C9A60": {
        "file_hint": "childoflight_recomp.136.cpp",
        "mode": "before",
        "anchors": [(
            "\t// lwz r29,156(r29)\n"
            "\tctx.r29.u64 = REX_LOAD_U32(ctx.r29.u32 + 156);\n"
            "\t// mr r3,r29\n"
        )],
        "recovery": _before_v1("r29", "0x824C9B04", "loc_824C9C18"),
        "label_anchor": None,
        "label": None,
        "skip_label": "loc_824C9C18",  # epilogue
    },
    "sub_82A60450": {
        "file_hint": "childoflight_recomp.184.cpp",
        "mode": "before",
        "anchors": [(
            "\t// lwz r30,156(r30)\n"
            "\tctx.r30.u64 = REX_LOAD_U32(ctx.r30.u32 + 156);\n"
            "\t// mr r3,r30\n"
        )],
        "recovery": _before_v1("r30", "0x82A604FC", "loc_82A605E8"),
        "label_anchor": None,
        "label": None,
        "skip_label": "loc_82A605E8",  # epilogue (the 605B0 join needs r9/r10/r11)
    },
    "sub_824C9DA8": {
        "file_hint": "childoflight_recomp.128.cpp",
        "mode": "before",
        "anchors": [(
            "\t// lwz r27,156(r6)\n"
            "\tctx.r27.u64 = REX_LOAD_U32(ctx.r6.u32 + 156);\n"
        )],
        "recovery": _before_v2("r27", "0x824C9F00", "loc_824C9FA0"),
        "label_anchor": None,
        "label": None,
        # State!=4 epilogue (returns r31, which is 0 at the guard point:
        # `li r31,0` at .128.cpp:11531). A2-R18-01: the old target
        # loc_824C9F8C did `mr r4,r28; mr r3,r29; bl sub_824C8600`, and r28
        # is STALE on the skip path -- its computation (`r28 = *(this+204)
        # + *(this+212)*60 - 60`, .128.cpp:11608) is jumped over -- while
        # sub_824C8600 dereferences r4 unconditionally (`lwz r11,0(r31)`).
        # loc_824C9FA0 reads no r28/r29, makes no calls, returns 0. The
        # 150 lines between the load and the call prepare a 9DA8-local temp
        # for the post-59F10 work; the epilogue does not read it, so
        # skipping the whole block on Alloc failure is safe (retried on
        # the next call of sub_824C9DA8; its host is vtable-reached, so
        # per-frame frequency is not statically proven).
        "skip_label": "loc_824C9FA0",
    },
    "sub_82A60C40": {
        "file_hint": "childoflight_recomp.98.cpp",
        "mode": "before",
        "anchors": [(
            "\t// lwz r28,156(r6)\n"
            "\tctx.r28.u64 = REX_LOAD_U32(ctx.r6.u32 + 156);\n"
        )],
        "recovery": _before_v2("r28", "0x82A60C84", "loc_82A60D64"),
        "label_anchor": None,
        "label": None,
        "skip_label": "loc_82A60D64",  # epilogue
    },
    "sub_824C99D8": {
        "file_hint": "childoflight_recomp.50.cpp",
        "mode": "before",
        "anchors": [(
            "\t// lwz r3,156(r6)\n"
            "\tctx.r3.u64 = REX_LOAD_U32(ctx.r6.u32 + 156);\n"
        )],
        "recovery": _before_v3(80, "0x824C9A10", "loc_824C9A48"),
        "label_anchor": None,
        "label": None,
        "skip_label": "loc_824C9A48",  # epilogue (shared with the 0FBB0-fail path)
    },
}

# --- RONDA 21: modo MULTI-TARGET (familia sub_82461508 + P20-A2-01) ---
# 62 sitios en 58 funciones (A2-R20-01, diferido en R20 por no caber en
# una extension de guardia normal: 116 inserciones). Dos inserciones por
# sitio con el MISMO skip label (auditado por funcion en
# hunt-v146-round21-fixes/work-a2/a1-136-sites.md, a2-148-156-sites.md y
# a3-other-mid-sites.md):
#   Guard-A (crash (i), campo de entrada == 0): DESPUES del `stw
#   r10,NNN(r1)` (o despues de la carga si no hay stw), NUNCA antes de la
#   carga -- el epilogo lee el slot NNN via sub_82A365C0 y el slot debe
#   estar escrito antes de cualquier salto (DESIGN-multi-target.md §9).
#   RECOVER (+136 ENTRY, 25): crea el sub-objeto como el ctor hermano
#   (Alloc(24, heap 4) via sub_824C4CB0 + Ctor sub_82434368, r4=1); si el
#   Alloc vuelve a fallar, goto skip. r6 se fija a 0x40C00000 como en el
#   ctor: sub_824C4CB0 elige r5=66 con ese valor (si no, r5=1) (§10).
#   SKIP-ONLY (37): solo `if (r3==0) goto skip` (sin recovery probado).
#   Guard-B (crash (ii), 61508 devuelve 0): DESPUES del `bl 61508`, antes
#   del `lwz rX,28(r3)`: `if (r3==0) goto skip`.
# Deteccion de aplicado POR TARGET (no por fichero): cada bloque lleva el
# tag `GUARD_R21_MT <func>+<off>-<kind>`; un fichero ya guardado (p. ej.
# .90.cpp con 5150) recibe sus targets MT nuevos en el mismo pase.
# P20-A2-01 (67 sitios `*(param+0)` -> 59F10): 0 guardables en R21 (A4:
# todos INDETERMINADO, dispatcher sin identificar) -- no esta aqui.
# Marcadores MT: 2 por sitio (Guard-A + Guard-B) + 1 DECLARE sub_82434368
# por fichero RECOVER cuyo header no lo declare (23) = 147 en total.

MT_MARKER = "GUARD_R21_MT"

_MT_GUARD_A_RECOVER = """\t// %(marker)s %(tag)s: +%(off)s es el sub-objeto creado por los ctores hermanos
\t// (Alloc(24, heap 4) via sub_824C4CB0 + Ctor sub_82434368, r4=1); los
\t// ctores ponen +%(off)s = 0 si el Alloc falla, y sub_82461508 lee [r3+8]
\t// -> SIGSEGV en base+8 (crash (i)). Si falta, se crea aqui como haria
\t// el ctor; si el Alloc vuelve a fallar se salta a %(skip)s (sin crash).
\t// r6 se fija a 0x40C00000 como en el ctor: sub_824C4CB0 elige r5=66 con
\t// ese valor (si no, r5=1); r6 es volatil y muerto aqui. %(base)s es no
\t// volatil: sobrevive al Alloc/ctor. r3 ya trae el valor del campo.
\tif (ctx.r3.u32 == 0) {
\t\tctx.r6.s64 = 1086324736;
\t\tctx.r4.s64 = 4;
\t\tctx.r3.s64 = 24;
\t\tctx.lr = %(lr)s;
\t\tsub_824C4CB0(ctx, base);
\t\tif (ctx.r3.u32 != 0) {
\t\t\tctx.r4.s64 = 1;
\t\t\tctx.lr = %(lr)s;
\t\t\tsub_82434368(ctx, base);
\t\t\tREX_STORE_U32(ctx.%(base)s.u32 + %(off)s, ctx.r3.u32);
\t\t}
\t}
\tif (ctx.r3.u32 == 0) goto %(skip)s;
"""

_MT_GUARD_A_SKIP = """\t// %(marker)s %(tag)s: +%(off)s puede llegar a 0 (el ctor/writer almacena 0
\t// si su Alloc falla); sub_82461508 lee [r3+8] -> SIGSEGV en base+8
\t// (crash (i)). Sin recovery probado para este offset: se salta a
\t// %(skip)s (sin crash, se descarta el mensaje de este frame).
\tif (ctx.r3.u32 == 0) goto %(skip)s;
"""

_MT_GUARD_B = """\t// %(marker)s %(tag)s: sub_82461508 devuelve 0 si su Alloc(32) fallo
\t// (crash (ii)); el `lwz rX,28(r3)` de abajo leeria [0+28] -> SIGSEGV
\t// en base+28. Se salta a %(skip)s (sin crash).
\tif (ctx.r3.u32 == 0) goto %(skip)s;
"""


def _mt_tag(mt):
    return f"{mt[0]}+{mt[2]}-{mt[3]}"


def mt_guard_a(mt):
    tag = _mt_tag(mt)
    # skip SIN el ':' de la definicion: es destino de goto, no etiqueta.
    skip = mt[10] if mt[10] is not None else mt[11][0].rstrip("\n").rstrip(":")
    if mt[9] == "RECOVER":
        return _MT_GUARD_A_RECOVER % {
            "marker": MT_MARKER, "tag": tag, "off": mt[2],
            "base": mt[8], "lr": mt[6], "skip": skip}
    return _MT_GUARD_A_SKIP % {
        "marker": MT_MARKER, "tag": tag, "off": mt[2], "skip": skip}


def mt_guard_b(mt):
    tag = _mt_tag(mt)
    # skip SIN el ':' de la definicion (destino de goto).
    skip = mt[10] if mt[10] is not None else mt[11][0].rstrip("\n").rstrip(":")
    return _MT_GUARD_B % {
        "marker": MT_MARKER, "tag": tag, "skip": skip}


# func, file_no, off, kind, load_base, slot, lr, deref, base,
# verdict, skip (existente) o None, new_label o None.
# new_label: (label, (anchor_lines...), label_after).
TARGETS_MT = [
    ("sub_82463320", 70, 136, "ENTRY", "r3", None, "0x82463338", "r11", "r30", "RECOVER", None, ('loc_82463320_skip:\n', ('\tctx.lr = 0x824635C8;', '\tsub_82410310(ctx, base);', '\t// addi r1,r1,176'), 2)),
    ("sub_82463830", 65, 136, "ENTRY", "r3", 768, "0x82463858", "r9", "r26", "RECOVER", "loc_82463DA8", None),
    ("sub_82463FC8", 182, 136, "ENTRY", "r3", 688, "0x82463FEC", "r9", "r30", "RECOVER", "loc_824642C8", None),
    ("sub_82464590", 173, 136, "ENTRY", "r3", 400, "0x824645B4", "r9", "r29", "RECOVER", "loc_82464788", None),
    ("sub_8246A8D8", 184, 136, "ENTRY", "r3", 496, "0x8246A8FC", "r9", "r30", "RECOVER", "loc_8246ADBC", None),
    ("sub_8246ADD0", 58, 136, "ENTRY", "r3", 768, "0x8246ADF4", "r9", "r30", "RECOVER", "loc_8246B278", None),
    ("sub_8246B698", 11, 136, "ENTRY", "r3", 912, "0x8246B6BC", "r9", "r24", "RECOVER", "loc_8246C0D4", None),
    ("sub_8246C508", 3, 136, "ENTRY", "r3", 752, "0x8246C52C", "r9", "r30", "RECOVER", "loc_8246C988", None),
    ("sub_8246CE08", 80, 136, "ENTRY", "r3", 480, "0x8246CE2C", "r9", "r30", "RECOVER", "loc_8246D21C", None),
    ("sub_8246D230", 106, 136, "ENTRY", "r3", 496, "0x8246D254", "r9", "r30", "RECOVER", "loc_8246D5B0", None),
    ("sub_8246E088", 79, 136, "ENTRY", "r3", 784, "0x8246E0AC", "r9", "r30", "RECOVER", "loc_8246E47C", None),
    ("sub_8246E950", 136, 136, "ENTRY", "r3", 784, "0x8246E974", "r9", "r29", "RECOVER", "loc_8246EE3C", None),
    ("sub_82470490", 168, 136, "ENTRY", "r3", 784, "0x824704B4", "r9", "r30", "RECOVER", "loc_824708D0", None),
    ("sub_82471AF8", 18, 136, "ENTRY", "r3", 784, "0x82471B1C", "r9", "r30", "RECOVER", "loc_82471EC8", None),
    ("sub_82471F10", 15, 136, "ENTRY", "r3", 480, "0x82471F34", "r9", "r30", "RECOVER", "loc_8247233C", None),
    ("sub_82472858", 103, 136, "ENTRY", "r3", 496, "0x8247287C", "r9", "r30", "RECOVER", "loc_82472B10", None),
    ("sub_82472D60", 50, 136, "ENTRY", "r3", 448, "0x82472D84", "r9", "r30", "RECOVER", "loc_82473118", None),
    ("sub_82473128", 5, 136, "ENTRY", "r3", 496, "0x8247314C", "r9", "r30", "RECOVER", "loc_82473484", None),
    ("sub_82473498", 169, 136, "ENTRY", "r3", 448, "0x824734BC", "r9", "r30", "RECOVER", "loc_82473898", None),
    ("sub_824738A8", 115, 136, "ENTRY", "r3", 560, "0x824738CC", "r9", "r30", "RECOVER", "loc_82473C00", None),
    ("sub_82473E50", 116, 136, "ENTRY", "r3", 448, "0x82473E74", "r9", "r30", "RECOVER", "loc_82474250", None),
    ("sub_8247A160", 89, 136, "ENTRY", "r3", 960, "0x8247A184", "r9", "r30", "RECOVER", "loc_8247A57C", None),
    ("sub_8247D2D0", 183, 136, "ENTRY", "r3", 480, "0x8247D2F4", "r9", "r30", "RECOVER", "loc_8247D654", None),
    ("sub_82480580", 84, 136, "ENTRY", "r3", 704, "0x824805A4", "r9", "r30", "RECOVER", "loc_82480910", None),
    ("sub_82487838", 117, 136, "ENTRY", "r3", 416, "0x8248785C", "r9", "r30", "RECOVER", "loc_82487AFC", None),
    ("sub_8246A018", 117, 148, "ENTRY", "r3", 496, "0x8246A03C", "r9", None, "SKIP-ONLY", "loc_8246A2E4", None),
    ("sub_8246C998", 102, 148, "ENTRY", "r3", 512, "0x8246C9BC", "r9", None, "SKIP-ONLY", "loc_8246CDF8", None),
    ("sub_824708E0", 97, 148, "ENTRY", "r3", 512, "0x82470904", "r9", None, "SKIP-ONLY", "loc_82470BC8", None),
    ("sub_82470BD8", 156, 148, "ENTRY", "r3", 480, "0x82470BFC", "r9", None, "SKIP-ONLY", "loc_82470EBC", None),
    ("sub_82470ED0", 85, 148, "ENTRY", "r3", 496, "0x82470EF4", "r9", None, "SKIP-ONLY", "loc_824711A0", None),
    ("sub_824714A0", 59, 148, "ENTRY", "r3", 768, "0x824714C4", "r9", None, "SKIP-ONLY", "loc_82471808", None),
    ("sub_82471818", 76, 148, "ENTRY", "r3", 496, "0x8247183C", "r9", None, "SKIP-ONLY", "loc_82471AE8", None),
    ("sub_82469A68", 99, 156, "ENTRY", "r3", 496, "0x82469A8C", "r9", None, "SKIP-ONLY", "loc_82469D2C", None),
    ("sub_8247F4C8", 110, 52, "ENTRY", "r3", None, "0x8247F4E0", "r11", None, "SKIP-ONLY", "loc_8247F5EC", None),
    ("sub_82485D98", 34, 140, "ENTRY", "r3", 688, "0x82485DBC", "r9", None, "SKIP-ONLY", "loc_824860AC", None),
    ("sub_824849A8", 87, 144, "ENTRY", "r3", 720, "0x824849CC", "r9", None, "SKIP-ONLY", "loc_82484E64", None),
    ("sub_82464CB8", 90, 152, "ENTRY", "r3", None, "0x82464CD0", "r11", None, "SKIP-ONLY", "loc_82464E9C", None),
    ("sub_82464EA8", 162, 152, "ENTRY", "r3", None, "0x82464EC0", "r11", None, "SKIP-ONLY", "loc_8246508C", None),
    ("sub_8246E490", 101, 152, "ENTRY", "r3", 800, "0x8246E4B4", "r9", None, "SKIP-ONLY", "loc_8246E93C", None),
    ("sub_8246EE50", 190, 152, "ENTRY", "r3", 1040, "0x8246EE74", "r9", None, "SKIP-ONLY", "loc_8246F360", None),
    ("sub_824770C0", 121, 152, "ENTRY", "r3", 416, "0x824770E4", "r9", None, "SKIP-ONLY", "loc_82477374", None),
    ("sub_82477468", 104, 152, "ENTRY", "r3", 416, "0x8247748C", "r9", None, "SKIP-ONLY", "loc_8247772C", None),
    ("sub_82478050", 152, 152, "ENTRY", "r3", 496, "0x82478074", "r9", None, "SKIP-ONLY", "loc_8247837C", None),
    ("sub_8247DCC8", 113, 152, "ENTRY", "r3", 448, "0x8247DD00", "r9", None, "SKIP-ONLY", "loc_8247DF34", None),
    ("sub_824711B0", 128, 168, "ENTRY", "r3", 512, "0x824711D4", "r9", "r30", "RECOVER", "loc_82471490", None),
    ("sub_824635D0", 2, 172, "ENTRY", "r3", 400, "0x824635F4", "r9", None, "SKIP-ONLY", "loc_82463820", None),
    ("sub_82486E78", 48, 172, "ENTRY", "r3", 688, "0x82486E9C", "r9", None, "SKIP-ONLY", "loc_8248720C", None),
    ("sub_8246C0E8", 88, 184, "ENTRY", "r3", 592, "0x8246C10C", "r9", None, "SKIP-ONLY", "loc_8246C4F8", None),
    ("sub_82469688", 73, 216, "ENTRY", "r3", 752, "0x824696AC", "r9", None, "SKIP-ONLY", "loc_82469A58", None),
    ("sub_8246A2F8", 53, 216, "ENTRY", "r3", 480, "0x8246A31C", "r9", None, "SKIP-ONLY", "loc_8246A5D8", None),
    ("sub_8246A5E8", 139, 216, "ENTRY", "r3", 480, "0x8246A60C", "r9", None, "SKIP-ONLY", "loc_8246A8C8", None),
    ("sub_82469D40", 187, 224, "ENTRY", "r3", 496, "0x82469D64", "r9", None, "SKIP-ONLY", "loc_8246A008", None),
    ("sub_82463FC8", 182, 136, "MID", "r30", None, "0x82464134", "r11", None, "SKIP-ONLY", "loc_824642C8", None),
    ("sub_82485428", 93, 136, "MID", "r30", None, "0x82485548", "r11", None, "SKIP-ONLY", None, ('loc_82485428_skip:\n', ('\tsub_82410310(ctx, base);', '\t// addi r1,r1,224'), 1)),
    ("sub_8246B398", 29, 172, "MID", "r31", None, "0x8246B4D0", "r11", None, "SKIP-ONLY", "loc_8246B68C", None),
    ("sub_8246F370", 96, 152, "MID", "r30", None, "0x8246F7A0", "r11", None, "SKIP-ONLY", "loc_8246F9F4", None),
    ("sub_8246FA08", 98, 152, "MID", "r30", None, "0x8246FD88", "r11", None, "SKIP-ONLY", "loc_8246FFA0", None),
    ("sub_824770C0", 121, 152, "MID", "r31", None, "0x8247722C", "r11", None, "SKIP-ONLY", "loc_82477374", None),
    ("sub_82477468", 104, 152, "MID", "r31", None, "0x824775D4", "r11", None, "SKIP-ONLY", "loc_8247772C", None),
    ("sub_82477740", 146, 152, "MID", "r29", None, "0x8247795C", "r11", None, "SKIP-ONLY", "loc_8247803C", None),
    ("sub_8247F780", 172, 140, "MID", "r3", None, "0x8247F7B8", "r11", None, "SKIP-ONLY", "loc_8247F9A4", None),
    ("sub_824849A8", 87, 144, "MID", "r30", None, "0x82484B14", "r11", None, "SKIP-ONLY", "loc_82484E64", None),
]

MT_IDS = {f"{t[0]}+{t[2]}-{t[3]}" for t in TARGETS_MT}

R22_MARKER = "GUARD_R22"

# RONDA 22: targets de insercion unica.
# (func, file_no, tag, anchor_lines, insert_after, check_reg, skip, new_label)
# anchor_lines: lineas verbatim; la insercion va tras `insert_after` de
# ellas (0 = antes del ancla). check_reg: registro que se testea a 0
# (r3 = retorno de la llamada / valor cargado; r31 = parametro del getter;
# r11 = campo +148 cargado). skip: etiqueta existente (sin ':') o None
# cuando new_label la crea. new_label: (label, anchor_lines, label_after),
# como en TARGETS_MT. El snippet es siempre SKIP-ONLY: si el valor es 0
# se salta al epilogo auditado (la funcion descarta el mensaje de este
# frame); nunca se crea el objeto aqui.
TARGETS_R22 = [
    ('sub_82478588', 1, 'sub_82478588+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r28,r11,-11828', '\tctx.r28.s64 = r11.s64 + -11828;', '\t// stw r28,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r28.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x824785C0;'), 0, 'r31', None, ('loc_82478588_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0)),
    ('sub_82478588', 1, 'sub_82478588+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82478674;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82478588_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0)),
    ('sub_82479070', 13, 'sub_82479070+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x824790A8;'), 0, 'r31', None, ('loc_82479070_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0)),
    ('sub_82479070', 13, 'sub_82479070+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247915C;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82479070_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0)),
    ('sub_82487E98', 178, 'sub_82487E98+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82487ED8;'), 0, 'r31', None, ('loc_82487E98_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0)),
    ('sub_82487E98', 178, 'sub_82487E98+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82487F8C;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82487E98_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0)),
    ('sub_8247E3B0', 74, 'sub_8247E3B0+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r23,r11,-11828', '\tctx.r23.s64 = r11.s64 + -11828;', '\t// stw r23,104(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 104, ctx.r23.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247E3FC;'), 0, 'r31', None, ('loc_8247E3B0_sib_skip:\n', ('\t// bl 0x8248c1d8', '\tctx.lr = 0x8247E4B0;', '\tsub_8248C1D8(ctx, base);', '\t// addi r3,r1,104', '\tctx.r3.s64 = ctx.r1.s64 + 104;'), 3)),
    ('sub_8247E3B0', 74, 'sub_8247E3B0+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247E4CC;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_8247E3B0_sib_skip:\n', ('\t// bl 0x8248c1d8', '\tctx.lr = 0x8247E4B0;', '\tsub_8248C1D8(ctx, base);', '\t// addi r3,r1,104', '\tctx.r3.s64 = ctx.r1.s64 + 104;'), 3)),
    ('sub_824796B0', 75, 'sub_824796B0+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x824796EC;'), 0, 'r31', None, ('loc_824796B0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0)),
    ('sub_824796B0', 75, 'sub_824796B0+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x824797A0;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_824796B0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0)),
    ('sub_82481728', 32, 'sub_82481728+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8248174C;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_824818B8', None),
    ('sub_82462278', 35, 'sub_82462278+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824622A0;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_824623B0', None),
    ('sub_82461CA0', 21, 'sub_82461CA0+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82461CBC;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82461E0C', None),
    ('sub_82462530', 147, 'sub_82462530+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82462560;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_824627D4', None),
    ('sub_82465098', 129, 'sub_82465098+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824650C0;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82465258', None),
    ('sub_82465EB8', 27, 'sub_82465EB8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82465EE8;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82466170', None),
    ('sub_824623C8', 135, 'sub_824623C8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824623F4;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82462518', None),
    ('sub_824627E8', 174, 'sub_824627E8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82462810;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82462924', None),
    ('sub_82462938', 16, 'sub_82462938+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82462960;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82462A74', None),
    ('sub_82467508', 146, 'sub_82467508+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82467530;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82467650', None),
    ('sub_824C74F0', 83, 'sub_824C74F0+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824C7620;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_824C74F0_r22_skip:\n', ('\t// addi r1,r1,384', '\tctx.r1.s64 = ctx.r1.s64 + 384;', '\t// b 0x82a36534'), 0)),
    ('sub_824C4E18', 7, 'sub_824C4E18+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824C4E90;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_824C4F4C', None),
    ('sub_824C4E18', 7, 'sub_824C4E18+61508B#2', ('\t// bl 0x82461508', '\tctx.lr = 0x824C4EF0;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_824C4F4C', None),
    ('sub_824C4F58', 28, 'sub_824C4F58+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824C4F74;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_824C4F58_r22_skip:\n', ('\t// mr r3,r31', '\tctx.r3.u64 = ctx.r31.u64;', '\t// addi r1,r1,112'), 0)),
    ('sub_82486410', 99, 'sub_82486410+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82486430;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82486410_r22_skip:\n', ('\tctx.r1.s64 = ctx.r1.s64 + 128;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);'), 0)),
    ('sub_82482F00', 57, 'sub_82482F00+GET8', ('\t// bl 0x8243a728', '\tctx.lr = 0x82482F24;', '\tsub_8243A728(ctx, base);'), 3, 'r3', None, ('loc_82482F00_r22_skip:\n', ('\t// mr r3,r28', '\tctx.r3.u64 = ctx.r28.u64;', '\t// ld r5,80(r1)'), 0)),
    ('sub_8247B7E0', 174, 'sub_8247B7E0+61508B-7B7E0', ('\t// lwz r3,8(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 8);'), 2, 'r3', None, ('loc_8247B7E0_r22_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0)),
    ('sub_82461640', 66, 'sub_82461640+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82461680;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82461640_r22_skip:\n', ('\tr11.u64 = REX_LOAD_U32(ctx.r1.u32 + 80);', '\t// cmplwi cr6,r11,0', '\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);'), 0)),
    ('sub_824616D8', 11, 'sub_824616D8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82461718;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_824616D8_r22_skip:\n', ('\tr11.u64 = REX_LOAD_U32(ctx.r1.u32 + 80);', '\t// cmplwi cr6,r11,0', '\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);'), 0)),
    ('sub_82461770', 153, 'sub_82461770+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824617B0;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82461770_r22_skip:\n', ('\tr11.u64 = REX_LOAD_U32(ctx.r1.u32 + 80);', '\t// cmplwi cr6,r11,0', '\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);'), 0)),
    ('sub_824618E8', 76, 'sub_824618E8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82461924;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_824618E8_r22_skip:\n', ('\tctx.r3.s64 = ctx.r1.s64 + 88;', '\t// bl 0x824127e8', '\tctx.lr = 0x824619A8;'), 0)),
    ('sub_82461A00', 109, 'sub_82461A00+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82461BC4;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82461A00_r22_skip:\n', ('\t// bl 0x82422a50', '\tctx.lr = 0x82461C54;', '\tsub_82422A50(ctx, base);', '\t// li r8,4', '\tctx.r8.s64 = 4;'), 5)),
    ('sub_82462A88', 17, 'sub_82462A88+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82462AC4;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82462A88_r22_skip:\n', ('\tctx.r3.s64 = ctx.r1.s64 + 88;', '\t// bl 0x824127e8', '\tctx.lr = 0x82462B50;'), 0)),
    ('sub_82462B88', 72, 'sub_82462B88+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82462C8C;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82462B88_r22_skip:\n', ('\tr11.u64 = REX_LOAD_U32(ctx.r1.u32 + 116);', '\t// cmplwi cr6,r11,0', '\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);'), 0)),
    ('sub_82464798', 91, 'sub_82464798+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824647FC;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82464798_r22_skip:\n', ('\tr11.u64 = REX_LOAD_U32(ctx.r1.u32 + 84);', '\t// cmplwi cr6,r11,0', '\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);'), 0)),
    ('sub_824665C8', 191, 'sub_824665C8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8246667C;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_824665C8_r22_skip:\n', ('\tr11.u64 = REX_LOAD_U32(ctx.r1.u32 + 88);', '\t// cmplwi cr6,r11,0', '\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);'), 0)),
    ('sub_824671B0', 190, 'sub_824671B0+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824671F0;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_824671B0_r22_skip:\n', ('\tr11.u64 = REX_LOAD_U32(ctx.r1.u32 + 80);', '\t// cmplwi cr6,r11,0', '\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);'), 0)),
    ('sub_82467938', 62, 'sub_82467938+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824679CC;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82467938_r22_skip:\n', ('\tr11.u64 = REX_LOAD_U32(ctx.r1.u32 + 100);', '\t// cmplwi cr6,r11,0', '\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);'), 0)),
    ('sub_82467C10', 40, 'sub_82467C10+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82467CA4;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82467C10_r22_skip:\n', ('\tr11.u64 = REX_LOAD_U32(ctx.r1.u32 + 100);', '\t// cmplwi cr6,r11,0', '\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);'), 0)),
    ('sub_8246C508', 3, 'sub_8246C508+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8246C7A0;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_8246C508_r22_skip:\n', ('\tctx.r3.s64 = ctx.r1.s64 + 120;', '\t// bl 0x8248b3d0', '\tctx.lr = 0x8246C980;'), 0)),
    ('sub_8246EE50', 190, 'sub_8246EE50+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8246F200;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_8246EE50_r22_skip:\n', ('\tctx.r3.s64 = ctx.r1.s64 + 88;', '\t// bl 0x8248ba00', '\tctx.lr = 0x8246F31C;'), 0)),
    ('sub_82477740', 146, 'sub_82477740+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82477AE4;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82477740_r22_skip:\n', ('loc_82477FF0:', '\t// lwz r11,120(r1)', '\tr11.u64 = REX_LOAD_U32(ctx.r1.u32 + 120);', '\t// cmplwi cr6,r11,0', '\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);'), 1)),
    ('sub_82477740', 146, 'sub_82477740+61508B#2', ('\t// bl 0x82461508', '\tctx.lr = 0x82477D7C;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82477740_r22_skip:\n', ('loc_82477FF0:', '\t// lwz r11,120(r1)', '\tr11.u64 = REX_LOAD_U32(ctx.r1.u32 + 120);', '\t// cmplwi cr6,r11,0', '\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);'), 1)),
    ('sub_82484348', 137, 'sub_82484348+GET8', ('\t// bl 0x8243a728', '\tctx.lr = 0x824844DC;', '\tsub_8243A728(ctx, base);'), 3, 'r3', None, ('loc_82484348_r22_skip:\n', ('\tctx.r3.u64 = REX_LOAD_U32(ctx.r1.u32 + 96);', '\t// cmplwi cr6,r3,0', '\tcr6.compare<uint32_t>(ctx.r3.u32, 0, ctx.xer);'), 0)),
    ('sub_824849A8', 87, 'sub_824849A8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82484CF0;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_824849A8_r22_skip:\n', ('\tctx.r3.s64 = ctx.r1.s64 + 128;', '\t// bl 0x824b4590', '\tctx.lr = 0x82484E5C;'), 0)),
    ('sub_82485628', 182, 'sub_82485628+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8248569C;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82485628_r22_skip:\n', ('\tctx.r3.u64 = REX_LOAD_U32(ctx.r1.u32 + 96);', '\t// cmplwi cr6,r3,0', '\tcr6.compare<uint32_t>(ctx.r3.u32, 0, ctx.xer);'), 0)),
    ('sub_82461E18', 12, 'sub_82461E18+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82461F58;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_8246226C', None),
    ('sub_824642D8', 134, 'sub_824642D8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8246435C;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_8246457C', None),
    ('sub_82465270', 36, 'sub_82465270+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82465310;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82465578', None),
    ('sub_82465588', 49, 'sub_82465588+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824656B0;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82465AD0', None),
    ('sub_82465C00', 25, 'sub_82465C00+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82465CD8;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82465EA8', None),
    ('sub_82466188', 193, 'sub_82466188+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824662B0;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_824665C0', None),
    ('sub_82466C08', 60, 'sub_82466C08+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82466D30;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82467040', None),
    ('sub_8246FFB0', 37, 'sub_8246FFB0+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824701D0;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82470488', None),
    ('sub_82487838', 117, 'sub_82487838+GET8', ('\t// bl 0x8243a728', '\tctx.lr = 0x824879A4;', '\tsub_8243A728(ctx, base);'), 3, 'r3', 'loc_82487AFC', None),
    ('sub_8247F780', 172, 'sub_8247F780+148', ('\t// lwz r11,148(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 148);'), 2, 'r11', 'loc_8247F9A4', None),
    ('sub_824818C8', 4, 'sub_824818C8+148', ('\t// lwz r11,148(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 148);'), 2, 'r11', None, ('loc_824818C8_r22_skip:\n', ('\t// bl 0x82410310', '\tctx.lr = 0x824819A8;', '\tsub_82410310(ctx, base);', '\t// addi r1,r1,192', '\tctx.r1.s64 = ctx.r1.s64 + 192;'), 3)),
]

R22_IDS = {t[2] for t in TARGETS_R22}


def _r22_comment(tag):
    """Comentario de una linea para el bloque R22 (por familia)."""
    if "+SIB" in tag:
        return ("getter lazy devuelve 0 si su Alloc falla; la carga "
                "`lwz r3,0(r31)` leeria [0+0] -> SIGSEGV en base+0")
    if tag.endswith("+148"):
        return ("+148 puede llegar a 0 (el ctor pone 0 si su Alloc(68) "
                "falla); el deref leeria [0+40] -> SIGSEGV en base+40")
    if tag.endswith("+GET8"):
        return ("getter lazy devuelve 0 si su Alloc falla; el deref "
                "`lwz rX,8(r3)` leeria [0+8] -> SIGSEGV en base+8")
    return ("sub_82461508 devuelve 0 si su Alloc(32) fallo (crash (ii)); "
            "el deref o el callee mediado leeria [0+16] -> SIGSEGV")


def _r22_snippet(tag, reg, skip):
    return ("\t// %s %s: %s\n"
            "\tif (ctx.%s.u32 == 0) goto %s;\n"
            % (R22_MARKER, tag, _r22_comment(tag), reg, skip))


R23_MARKER = "GUARD_R23"

# RONDA 23: targets de insercion unica (26 sitios crash-(ii) diferidos de R22).
# (func, file_no, tag, anchor_lines, insert_after, check_reg, skip, new_label)
# Mismo formato y misma semantica que TARGETS_R22 (Fase 2b): ancla de 3
# lineas (`// bl 0x82461508`, `ctx.lr`, `sub_82461508`), insert_after=3,
# check_reg='r3' (retorno de 61508: 0 si su Alloc(32) fallo), skip a la
# etiqueta existente del epilogo o a etiqueta nueva `loc_<func>_r23_skip`
# antes del primer paso seguro de la cola (sufijo auditado: solo dtores
# null-safe sobre slots construidos/a cero/pre-call, INLINE-FREE de slots
# evidenciados, y el epilogo 82A365C0 con slot escrito antes de la llamada;
# 8C1D8 y 8BA00-sobre-temp-destruido NUNCA corren en el camino del skip).
# 16 skips a etiqueta existente, 10 a etiqueta nueva (9 distintas: los dos
# sitios de 6E950 comparten `loc_8246E950_r23_skip`). Tags `+61508B` /
# `+61508B#2` (segunda llamada en la funcion, precedente R22 C4E18/77740);
# 7E3B0 lleva `+61508B-cola` (la cola destruye objetos del cuerpo saltado).
TARGETS_R23 = [
    ('sub_82463830', 65, 'sub_82463830+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82463AA4;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82463830_r23_skip:\n', ('\t// addi r3,r1,80', '\tctx.r3.s64 = ctx.r1.s64 + 80;', '\t// bl 0x82410310', '\tctx.lr = 0x82463DA0;', '\tsub_82410310(ctx, base);'), 0)),
    ('sub_82464A08', 4, 'sub_82464A08+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82464A4C;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82464A08_r23_skip:\n', ('\tctx.lr = 0x82464C84;', '\tsub_82410310(ctx, base);', '\t// mr r3,r31', '\tctx.r3.u64 = ctx.r31.u64;', '\t// addi r1,r1,256', '\tctx.r1.s64 = ctx.r1.s64 + 256;', '\t// b 0x82a36540'), 2)),
    ('sub_82465AD8', 170, 'sub_82465AD8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82465B44;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82465AD8_r23_skip:\n', ('\tsub_8248B698(ctx, base);', '\t// mr r3,r31', '\tctx.r3.u64 = ctx.r31.u64;', '\t// addi r1,r1,160', '\tctx.r1.s64 = ctx.r1.s64 + 160;', '\t// b 0x82a36544'), 1)),
    ('sub_824667B0', 71, 'sub_824667B0+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824667F8;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82466910', None),
    ('sub_82466948', 132, 'sub_82466948+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824669CC;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82466948_r23_skip:\n', ('\t// lwz r3,400(r1)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r1.u32 + 400);', '\t// bl 0x82a365c0', '\tctx.lr = 0x82466BF8;', '\tsub_82A365C0(ctx, base);'), 0)),
    ('sub_82467668', 14, 'sub_82467668+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824676A4;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_8246779C', None),
    ('sub_82467DB0', 51, 'sub_82467DB0+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82467E94;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_824681AC', None),
    ('sub_82468EA8', 151, 'sub_82468EA8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82468EE0;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82469154', None),
    ('sub_8246B698', 11, 'sub_8246B698+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8246B8D0;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_8246C0D4', None),
    ('sub_8246C0E8', 88, 'sub_8246C0E8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8246C3A8;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_8246C0E8_r23_skip:\n', ('\t// addi r3,r1,160', '\tctx.r3.s64 = ctx.r1.s64 + 160;', '\t// bl 0x821edbf8', '\tctx.lr = 0x8246C4D0;', '\tsub_821EDBF8(ctx, base);'), 0)),
    ('sub_8246C998', 102, 'sub_8246C998+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8246CBD4;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_8246CDF8', None),
    ('sub_8246CE08', 80, 'sub_8246CE08+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8246D038;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_8246D214', None),
    ('sub_8246E490', 101, 'sub_8246E490+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8246E70C;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_8246E928', None),
    ('sub_8246E950', 136, 'sub_8246E950+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8246EBE8;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_8246E950_r23_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x82410310', '\tctx.lr = 0x8246EE2C;', '\tsub_82410310(ctx, base);'), 0)),
    ('sub_8246E950', 136, 'sub_8246E950+61508B#2', ('\t// bl 0x82461508', '\tctx.lr = 0x8246EC58;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_8246E950_r23_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x82410310', '\tctx.lr = 0x8246EE2C;', '\tsub_82410310(ctx, base);'), 0)),
    ('sub_82470490', 168, 'sub_82470490+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82470738;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_824708D0', None),
    ('sub_82478050', 152, 'sub_82478050+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824781D8;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82478050_r23_skip:\n', ('\t// addi r3,r1,96', '\tctx.r3.s64 = ctx.r1.s64 + 96;', '\t// bl 0x8248b3d0', '\tctx.lr = 0x82478374;', '\tsub_8248B3D0(ctx, base);'), 0)),
    ('sub_82485790', 52, 'sub_82485790+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824858A0;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82485B14', None),
    ('sub_824665C8', 191, 'sub_824665C8+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82466650;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82466798', None),
    ('sub_82466948', 132, 'sub_82466948+61508B#2', ('\t// bl 0x82461508', '\tctx.lr = 0x82466B18;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82466BE0', None),
    ('sub_82467048', 104, 'sub_82467048+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824670C8;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82467198', None),
    ('sub_82467248', 111, 'sub_82467248+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x824672BC;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_8246738C', None),
    ('sub_824673A0', 152, 'sub_824673A0+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82467418;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_824674F0', None),
    ('sub_82467AD0', 119, 'sub_82467AD0+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x82467B40;', '\tsub_82461508(ctx, base);'), 3, 'r3', 'loc_82467BFC', None),
    ('sub_8247E3B0', 74, 'sub_8247E3B0+61508B-cola', ('\t// bl 0x82461508', '\tctx.lr = 0x8247E818;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_8247E3B0_r23_cola_skip:\n', ('\tctx.lr = 0x8247E90C;', '\tsub_8248BA00(ctx, base);', '\t// mr r3,r29', '\tctx.r3.u64 = ctx.r29.u64;', '\t// addi r1,r1,416', '\tctx.r1.s64 = ctx.r1.s64 + 416;', '\t// b 0x82a36534'), 2)),
    ('sub_8247E918', 22, 'sub_8247E918+61508B', ('\t// bl 0x82461508', '\tctx.lr = 0x8247ECA8;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_8247E918_r23_skip:\n', ('\tctx.lr = 0x8247ED98;', '\tsub_8248BA00(ctx, base);', '\t// mr r3,r29', '\tctx.r3.u64 = ctx.r29.u64;', '\t// addi r1,r1,224', '\tctx.r1.s64 = ctx.r1.s64 + 224;', '\t// b 0x82a36544'), 2)),
]

R23_IDS = {t[2] for t in TARGETS_R23}


def _r23_comment(tag):
    """Comentario de una linea para el bloque R23 (familia crash (ii))."""
    if tag.endswith("-cola"):
        return ("sub_82461508 devuelve 0 si su Alloc(32) fallo (crash (ii)); "
                "la cola destruiria objetos no construidos (8C1D8 muta, "
                "8BA00 sobre temp destruido) -> SIGSEGV")
    return ("sub_82461508 devuelve 0 si su Alloc(32) fallo (crash (ii)); "
            "el deref o el callee mediado leeria [0+16] -> SIGSEGV")


def _r23_snippet(tag, reg, skip):
    return ("\t// %s %s: %s\n"
            "\tif (ctx.%s.u32 == 0) goto %s;\n"
            % (R23_MARKER, tag, _r23_comment(tag), reg, skip))


R24_MARKER = "GUARD_R24"

# RONDA 24 (A2): 73 sitios crash-(iii) + T1 B1/B2 (guardia dentro de
# sub_82459F10). (func, file_no, tag, anchor_lines, insert_after, check_reg,
# skip, new_label, custom). Mismo formato y misma semantica que TARGETS_R23
# (Fase 2d): ancla de 3 lineas (`// bl 0x82459f10`, `ctx.lr`, `sub_82459F10`),
# insert_after=3, check_reg='r3' (retorno de 59F10: 0 si su Alloc(56) fallo),
# skip a la etiqueta existente del camino "campo==0" (branch taken-on-zero)
# o a etiqueta nueva `loc_<func>_r24_skip` en el fall-through del chequeo
# del campo (branch taken-on-nonzero). Cada sufijo auditado por
# d_analyze24b.py (simulacion de sufijo con tracking de registros
# envenenados + evidencia de slots + reglas de dtores/free; filtro de
# alcanzabilidad desde el corte). 50 skips a etiqueta nueva, 23 a etiqueta
# existente, 1 custom (B2, multi-linea, no el formato estandar).
# Tags `+59F10` / `+59F10#2` (segunda llamada en la funcion).
# B1 `+59F10B-enter`: tras el beq flag==0 de 59F10, `if (r29==0) goto
# loc_82459F48` (r29 = holder = *(this+0); sin llamadas entre F30 y el beq).
# B2 `+59F10B-leave`: tras el beq flag==0 de 9F84, recarga el holder via el
# back-pointer del lazy (lazy+52 = this, ctor 596A8; holder = *(this+0)) y
# salta el Leave si es 0 (custom snippet, elemento 9 del target).
TARGETS_R24 = [
    ('sub_8246C998', 102, 'sub_8246C998+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246CB04;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246C998_r24_skip:\n', ('\t// bne cr6,0x8246cbb8', '\tif (!cr6.eq) goto loc_8246CBB8;'), 2), None),
    ('sub_82467048', 104, 'sub_82467048+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824670B8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_82467198', None, None),
    ('sub_82461A00', 109, 'sub_82461A00+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82461A24;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82461A00_r24_skip:\n', ('\t// bne cr6,0x82461ad8', '\tif (!cr6.eq) goto loc_82461AD8;'), 2), None),
    ('sub_8246B698', 11, 'sub_8246B698+59F10#1', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246B7E8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246B698_r24_skip:\n', ('\t// bne cr6,0x8246b898', '\tif (!cr6.eq) goto loc_8246B898;'), 2), None),
    ('sub_8246B698', 11, 'sub_8246B698+59F10#2', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246BC8C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246B698_r24_skip2:\n', ('\t// bne cr6,0x8246bd9c', '\tif (!cr6.eq) goto loc_8246BD9C;'), 2), None),
    ('sub_82473E50', 116, 'sub_82473E50+59F10#1', ('\t// bl 0x82459f10', '\tctx.lr = 0x82473FC4;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82473E50_r24_skip:\n', ('\t// bne cr6,0x82474080', '\tif (!cr6.eq) goto loc_82474080;'), 2), None),
    ('sub_82473E50', 116, 'sub_82473E50+59F10#2', ('\t// bl 0x82459f10', '\tctx.lr = 0x82474088;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82473E50_r24_skip2:\n', ('\t// bne cr6,0x82474130', '\tif (!cr6.eq) goto loc_82474130;'), 2), None),
    ('sub_8245BBF8', 118, 'sub_8245BBF8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245BC14;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_8245BC34', None, None),
    ('sub_8245D6E0', 122, 'sub_8245D6E0+59F10#1', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245D754;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245D6E0_r24_skip:\n', ('\t// bne cr6,0x8245d7f0', '\tif (!cr6.eq) goto loc_8245D7F0;'), 2), None),
    ('sub_8245D6E0', 122, 'sub_8245D6E0+59F10#2', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245D7F8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245D6E0_r24_skip2:\n', ('\t// bne cr6,0x8245d89c', '\tif (!cr6.eq) goto loc_8245D89C;'), 2), None),
    ('sub_82465098', 129, 'sub_82465098+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824651A8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82465098_r24_skip:\n', ('\t// bne cr6,0x824651cc', '\tif (!cr6.eq) goto loc_824651CC;'), 2), None),
    ('sub_824C8940', 129, 'sub_824C8940+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C89D0;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_824C8A54', None, None),
    ('sub_82466948', 132, 'sub_82466948+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82466990;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82466948_r24_skip:\n', ('\t// bne cr6,0x824669c4', '\tif (!cr6.eq) goto loc_824669C4;'), 2), None),
    ('sub_8246E950', 136, 'sub_8246E950+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246EABC;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246E950_r24_skip:\n', ('\t// bne cr6,0x8246ebc4', '\tif (!cr6.eq) goto loc_8246EBC4;'), 2), None),
    ('sub_824C9A60', 136, 'sub_824C9A60+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C9B04;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_824C9C18', None, None),
    ('sub_824875C0', 148, 'sub_824875C0+59F10#1', ('\t// bl 0x82459f10', '\tctx.lr = 0x82487638;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_824875C0_r24_skip:\n', ('\t// bne cr6,0x824876e0', '\tif (!cr6.eq) goto loc_824876E0;'), 2), None),
    ('sub_824875C0', 148, 'sub_824875C0+59F10#2', ('\t// bl 0x82459f10', '\tctx.lr = 0x824876E8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_824875C0_r24_skip2:\n', ('\t// bne cr6,0x82487794', '\tif (!cr6.eq) goto loc_82487794;'), 2), None),
    ('sub_82471F10', 15, 'sub_82471F10+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82472084;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82471F10_r24_skip:\n', ('\t// bne cr6,0x82472140', '\tif (!cr6.eq) goto loc_82472140;'), 2), None),
    ('sub_8245DA58', 161, 'sub_8245DA58+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245DA7C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245DA58_r24_skip:\n', ('\t// bne cr6,0x8245db3c', '\tif (!cr6.eq) goto loc_8245DB3C;'), 2), None),
    ('sub_8247C4F0', 161, 'sub_8247C4F0+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247C614;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8247C4F0_r24_skip:\n', ('\t// bne cr6,0x8247c6b8', '\tif (!cr6.eq) goto loc_8247C6B8;'), 2), None),
    ('sub_82470490', 168, 'sub_82470490+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824705FC;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82470490_r24_skip:\n', ('\t// bne cr6,0x82470704', '\tif (!cr6.eq) goto loc_82470704;'), 2), None),
    ('sub_82473498', 169, 'sub_82473498+59F10#1', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247360C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82473498_r24_skip:\n', ('\t// bne cr6,0x824736c8', '\tif (!cr6.eq) goto loc_824736C8;'), 2), None),
    ('sub_82473498', 169, 'sub_82473498+59F10#2', ('\t// bl 0x82459f10', '\tctx.lr = 0x824736D0;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82473498_r24_skip2:\n', ('\t// bne cr6,0x82473778', '\tif (!cr6.eq) goto loc_82473778;'), 2), None),
    ('sub_82462A88', 17, 'sub_82462A88+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82462B08;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82462A88_r24_skip:\n', ('\t// bne cr6,0x82462b1c', '\tif (!cr6.eq) goto loc_82462B1C;'), 2), None),
    ('sub_82465AD8', 170, 'sub_82465AD8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82465B10;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82465AD8_r24_skip:\n', ('\t// bne cr6,0x82465b3c', '\tif (!cr6.eq) goto loc_82465B3C;'), 2), None),
    ('sub_82486878', 170, 'sub_82486878+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82486B10;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_82486BCC', None, None),
    ('sub_8247B7E0', 174, 'sub_8247B7E0+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247B814;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8247B7E0_r24_skip:\n', ('\t// bne cr6,0x8247b8b8', '\tif (!cr6.eq) goto loc_8247B8B8;'), 2), None),
    ('sub_82471AF8', 18, 'sub_82471AF8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82471C6C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82471AF8_r24_skip:\n', ('\t// bne cr6,0x82471d7c', '\tif (!cr6.eq) goto loc_82471D7C;'), 2), None),
    ('sub_8245F1D0', 181, 'sub_8245F1D0+59F10#1', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245F1E8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245F1D0_r24_skip:\n', ('\t// bne cr6,0x8245f298', '\tif (!cr6.eq) goto loc_8245F298;'), 2), None),
    ('sub_8245F1D0', 181, 'sub_8245F1D0+59F10#2', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245F2A0;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_8245F40C', None, None),
    ('sub_8246A8D8', 184, 'sub_8246A8D8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246AA44;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246A8D8_r24_skip:\n', ('\t// bne cr6,0x8246ab2c', '\tif (!cr6.eq) goto loc_8246AB2C;'), 2), None),
    ('sub_82A60450', 184, 'sub_82A60450+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82A604FC;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_82A605B0', None, None),
    ('sub_8245D328', 189, 'sub_8245D328+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245D39C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245D328_r24_skip:\n', ('\t// bne cr6,0x8245d438', '\tif (!cr6.eq) goto loc_8245D438;'), 2), None),
    ('sub_8247B340', 191, 'sub_8247B340+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247B37C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8247B340_r24_skip:\n', ('\t// bne cr6,0x8247b43c', '\tif (!cr6.eq) goto loc_8247B43C;'), 2), None),
    ('sub_8245DD28', 21, 'sub_8245DD28+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245DD40;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_8245DD68', None, None),
    ('sub_8245E538', 22, 'sub_8245E538+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245E5F8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_8245E61C', None, None),
    ('sub_8247E918', 22, 'sub_8247E918+59F10#1', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247E954;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8247E918_r24_skip:\n', ('\t// bne cr6,0x8247ea1c', '\tif (!cr6.eq) goto loc_8247EA1C;'), 2), None),
    ('sub_8247E918', 22, 'sub_8247E918+59F10#2', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247EA24;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8247E918_r24_skip2:\n', ('\t// bne cr6,0x8247eaf8', '\tif (!cr6.eq) goto loc_8247EAF8;'), 2), None),
    ('sub_8245BC80', 26, 'sub_8245BC80+59F10#1', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245BC98;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245BC80_r24_skip:\n', ('\t// bne cr6,0x8245bd48', '\tif (!cr6.eq) goto loc_8245BD48;'), 2), None),
    ('sub_8245BC80', 26, 'sub_8245BC80+59F10#2', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245BD50;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245BC80_r24_skip2:\n', ('\t// bne cr6,0x8245bdec', '\tif (!cr6.eq) goto loc_8245BDEC;'), 2), None),
    ('sub_82465EB8', 27, 'sub_82465EB8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82465FCC;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82465EB8_r24_skip:\n', ('\t// bne cr6,0x82465ff0', '\tif (!cr6.eq) goto loc_82465FF0;'), 2), None),
    ('sub_8246C508', 3, 'sub_8246C508+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246C674;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246C508_r24_skip:\n', ('\t// bne cr6,0x8246c77c', '\tif (!cr6.eq) goto loc_8246C77C;'), 2), None),
    ('sub_824C4D70', 32, 'sub_824C4D70+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C4DC0;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_824C4DF0', None, None),
    ('sub_82485D98', 34, 'sub_82485D98+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82485F04;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82485D98_r24_skip:\n', ('\t// bne cr6,0x8248600c', '\tif (!cr6.eq) goto loc_8248600C;'), 2), None),
    ('sub_8245BE78', 38, 'sub_8245BE78+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245BE90;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245BE78_r24_skip:\n', ('\t// bne cr6,0x8245bf3c', '\tif (!cr6.eq) goto loc_8245BF3C;'), 2), None),
    ('sub_8246D868', 43, 'sub_8246D868+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246D948;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246D868_r24_skip:\n', ('\t// bne cr6,0x8246da5c', '\tif (!cr6.eq) goto loc_8246DA5C;'), 2), None),
    ('sub_8247BA90', 45, 'sub_8247BA90+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247BBB4;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8247BA90_r24_skip:\n', ('\t// bne cr6,0x8247bc58', '\tif (!cr6.eq) goto loc_8247BC58;'), 2), None),
    ('sub_824C4B70', 46, 'sub_824C4B70+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C4B98;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_824C4B70_r24_skip:\n', ('\tcr6.compare<uint32_t>(r11.u32, 0, ctx.xer);', '\t// bne cr6,0x824c4be4', '\tif (!cr6.eq) goto loc_824C4BE4;'), 3), None),
    ('sub_82486E78', 48, 'sub_82486E78+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8248701C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82486E78_r24_skip:\n', ('\t// bne cr6,0x8248710c', '\tif (!cr6.eq) goto loc_8248710C;'), 2), None),
    ('sub_82472D60', 50, 'sub_82472D60+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82472ED4;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82472D60_r24_skip:\n', ('\t// bne cr6,0x82472f80', '\tif (!cr6.eq) goto loc_82472F80;'), 2), None),
    ('sub_824C99D8', 50, 'sub_824C99D8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C9A10;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_824C9A48', None, None),
    ('sub_82467DB0', 51, 'sub_82467DB0+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82468010;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_82468074', None, None),
    ('sub_824681C0', 56, 'sub_824681C0+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824681F4;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_82468270', None, None),
    ('sub_82474328', 56, 'sub_82474328+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247435C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_824743D4', None, None),
    ('sub_82468290', 57, 'sub_82468290+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824682BC;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_82468374', None, None),
    ('sub_824C4C00', 57, 'sub_824C4C00+59F10#1', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C4C3C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_824C4C94', None, None),
    ('sub_824C4C00', 57, 'sub_824C4C00+59F10#2', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C4C54;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_824C4C8C', None, None),
    ('sub_824C4C00', 57, 'sub_824C4C00+59F10#3', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C4C70;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_824C4C8C', None, None),
    ('sub_8246ADD0', 58, 'sub_8246ADD0+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246AF3C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246ADD0_r24_skip:\n', ('\t// bne cr6,0x8246b088', '\tif (!cr6.eq) goto loc_8246B088;'), 2), None),
    ('sub_824714A0', 59, 'sub_824714A0+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82471614;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_824714A0_r24_skip:\n', ('\t// bne cr6,0x82471724', '\tif (!cr6.eq) goto loc_82471724;'), 2), None),
    ('sub_8247BD40', 64, 'sub_8247BD40+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247BE64;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8247BD40_r24_skip:\n', ('\t// bne cr6,0x8247bf08', '\tif (!cr6.eq) goto loc_8247BF08;'), 2), None),
    ('sub_82463830', 65, 'sub_82463830+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246399C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82463830_r24_skip:\n', ('\t// bne cr6,0x82463a80', '\tif (!cr6.eq) goto loc_82463A80;'), 2), None),
    ('sub_824667B0', 71, 'sub_824667B0+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824667E8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_82466910', None, None),
    ('sub_82462B88', 72, 'sub_82462B88+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82462BC0;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82462B88_r24_skip:\n', ('\t// bne cr6,0x82462bfc', '\tif (!cr6.eq) goto loc_82462BFC;'), 2), '\t// GUARD_R24 sub_82462B88+59F10: 59F10 devolvio 0 (lazy *(r30+136) nulo en\n\t// el llamador); la cola tras loc_82462B88_r24_skip espera r31==0 (el\n\t// `li r31,0` de la region saltada) y r11==-32253 (el `lis r11,-32253`\n\t// de la region saltada; addi r4,r11,23694 -> 0x82035C8E, string para\n\t// 12398). Sin el restore, r31/r11 son basura del llamador y 12398\n\t// leeria de un puntero incorrecto. Reparacion R31 (migracion 0d).\n\tif (ctx.r3.u32 == 0) {\n\t\tctx.r31.s64 = 0;\n\t\tr11.s64 = -2113732608;\n\t\tgoto loc_82462B88_r24_skip;\n\t}\n'),
    ('sub_82469688', 73, 'sub_82469688+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824697F4;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82469688_r24_skip:\n', ('\t// bne cr6,0x824698f8', '\tif (!cr6.eq) goto loc_824698F8;'), 2), None),
    ('sub_8246CE08', 80, 'sub_8246CE08+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246CF74;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246CE08_r24_skip:\n', ('\t// bne cr6,0x8246d028', '\tif (!cr6.eq) goto loc_8246D028;'), 2), None),
    ('sub_82480580', 84, 'sub_82480580+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824806EC;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82480580_r24_skip:\n', ('\t// bne cr6,0x824807f0', '\tif (!cr6.eq) goto loc_824807F0;'), 2), None),
    ('sub_824C8018', 86, 'sub_824C8018+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C80A8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_824C81CC', None, None),
    ('sub_824849A8', 87, 'sub_824849A8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82484C54;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_824849A8_r24_skip:\n', ('\t// bne cr6,0x82484cd4', '\tif (!cr6.eq) goto loc_82484CD4;'), 2), None),
    ('sub_8246C0E8', 88, 'sub_8246C0E8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246C254;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246C0E8_r24_skip:\n', ('\t// bne cr6,0x8246c308', '\tif (!cr6.eq) goto loc_8246C308;'), 2), None),
    ('sub_8247A160', 89, 'sub_8247A160+59F10#1', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247A2D4;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_8247A3F0', None, None),
    ('sub_8247A160', 89, 'sub_8247A160+59F10#2', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247A2EC;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_8247A3E8', None, None),
    ('sub_82A60C40', 98, 'sub_82A60C40+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82A60C84;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_82A60D64', None, None),
    ('sub_82459F10', 63, 'sub_82459F10+59F10B-enter', ('\tctx.r10.u64 = REX_LOAD_U8(ctx.r30.u32 + -25098);', '\t// cmplwi cr6,r10,0', '\tcr6.compare<uint32_t>(ctx.r10.u32, 0, ctx.xer);', '\t// beq cr6,0x82459f48', '\tif (cr6.eq) goto loc_82459F48;'), 5, 'r29', 'loc_82459F48', None, None),
    ('sub_82459F10', 63, 'sub_82459F10+59F10B-leave', ('\tctx.r10.u64 = REX_LOAD_U8(ctx.r30.u32 + -25098);', '\t// cmplwi cr6,r10,0', '\tcr6.compare<uint32_t>(ctx.r10.u32, 0, ctx.xer);', '\t// beq cr6,0x82459f98', '\tif (cr6.eq) goto loc_82459F98;'), 5, None, 'loc_82459F98', None, '\t// GUARD_R24 sub_82459F10+59F10B-leave: holder nulo en sub_82459F10 (crash R23-1): *(this+0)==0 cuando el ctor sub_8242EAC8 no lo lleno (global 0x82D17744==0, 26CF8==0 o Alloc(20) fallo); el Enter se salto en B1 pero el Leave leeria [r29+0] -> SIGSEGV en base+0. Simple-B2 (R26): r29 ES el holder en este punto (cargado en 9647, nunca reasignado en 59F10; sobrevive a 4CB0/596A8 por save/restore de clausuras, y los hooks host solo escriben ctx.r3); si r29==0 el Enter nunca corrio en esta invocacion, asi que saltar el Leave es equilibrado. Sin recarga: la recarga vieja via *(r3+52) solo era correcta en los caminos Alloc (donde r3 es el lazy nuevo) y leia un campo dependiente del contenedor en los caminos already-set.\n\tif (ctx.r29.u32 == 0) goto loc_82459F98;\n'),
]

R24_IDS = {t[2] for t in TARGETS_R24}


def _r24_comment(tag):
    """Comentario de una linea para el bloque R24 (familia crash (iii))."""
    if tag.endswith("59F10B-enter"):
        return ("sub_82459F10: holder *(this+0)==0 (ctor 2EAC8 no lo lleno); "
                "el Enter leeria [r29+0] -> SIGSEGV en base+0 (crash R23-1)")
    if tag.endswith("59F10B-leave"):
        return ("sub_82459F10: holder recargado via lazy+52==0 -> el Leave "
                "leeria [r29+0] -> SIGSEGV en base+0 (crash R23-1)")
    return ("sub_82459F10 devuelve 0 si su Alloc(56) fallo (crash (iii)); "
            "el deref +48 o el callee mediado leeria [0+48] -> SIGSEGV")


def _r24_snippet(tag, reg, skip):
    return ("\t// %s %s: %s\n"
            "\tif (ctx.%s.u32 == 0) goto %s;\n"
            % (R24_MARKER, tag, _r24_comment(tag), reg, skip))


R25_MARKER = "GUARD_R25"

# RONDA 25 (A2): P20-A2-01, los 57 sitios fam67 sin guardia SIB R22 (de
# 67; los 10 restantes ya tienen SIB R22) + 6FFB0 (crash-(iii)
# NEEDS-MANUAL, con snippet custom que replica el estado de la region
# saltada). (func, file_no, tag, anchor_lines, insert_after, check_reg,
# skip, new_label, custom). Mismo formato y misma semantica que
# TARGETS_R24 (Fase 2d): ancla de 8 lineas SIB1
# (`// lwz r3,0(r31)` + carga + addi/stw + `bl 0x82459f10` + lr) o 7
# lineas SIB2 (carga + `bl 0x82459f10` + lr + llamada + `lwz r11,48(r3)`),
# insert_after=0 (la guardia va ANTES de la carga), check_reg='r31' (el
# contenedor: 0 si un getter hermano aguas arriba devolvio 0 porque su
# Alloc fallo, p. ej. 3A728 Alloc(12)), skip a etiqueta nueva
# `loc_<func>_sib_skip` en el epilogo (antes del dtor final 8BA00 del
# temp construido a la entrada; compartida por los 2 sitios de la
# funcion, como R22 SIB1/SIB2). Cada sufijo auditado por d_analyze25.py
# (simulacion de sufijo con tracking de registros envenenados desde r31
# + evidencia de slots + reglas de dtores/free + filtro de alcanzabilidad
# ON_PATH entrada->guardia + chequeo r1). 41 etiquetas nuevas, 40
# ficheros tocados. Tags `+SIB1` / `+SIB2` (orden de llamada en la
# funcion). 6FFB0 lleva snippet custom (9o elemento): replica r31=0 y
# [r1+96]=[r1+100]=0 antes de saltar; verificado a mano (sufijo [9011,
# 9095]: r31 solo se almacena, [r1+96] se carga en 9057 con r4=0 en el
# camino cero). Todos los snippets sin backslashes (leccion del run #46).
TARGETS_R25 = [
    ('sub_82479288', 100, 'sub_82479288+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x824792C0;'), 0, 'r31', None, ('loc_82479288_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82479288', 100, 'sub_82479288+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82479374;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82479288_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8246DF30', 107, 'sub_8246DF30+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8246DF64;'), 0, 'r31', None, ('loc_8246DF30_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247ADD0', 107, 'sub_8247ADD0+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247AE0C;'), 0, 'r31', None, ('loc_8247ADD0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82485128', 109, 'sub_82485128+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82485164;'), 0, 'r31', None, ('loc_82485128_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// addi r10,r11,-11828', '\tctx.r10.s64 = r11.s64 + -11828;', '\t// stw r10,0(r29)', '\tREX_STORE_U32(ctx.r29.u32 + 0, ctx.r10.u32);', '\t// bl 0x8248ba00'), 0), None),
    ('sub_824631C8', 112, 'sub_824631C8+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82463200;'), 0, 'r31', None, ('loc_824631C8_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82476368', 119, 'sub_82476368+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x824763A0;'), 0, 'r31', None, ('loc_82476368_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82476368', 119, 'sub_82476368+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82476454;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82476368_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82482C50', 122, 'sub_82482C50+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82482C88;'), 0, 'r31', None, ('loc_82482C50_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247FD90', 123, 'sub_8247FD90+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247FDC8;'), 0, 'r31', None, ('loc_8247FD90_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247FD90', 123, 'sub_8247FD90+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247FE7C;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_8247FD90_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_824813B8', 125, 'sub_824813B8+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r28,r11,-11828', '\tctx.r28.s64 = r11.s64 + -11828;', '\t// stw r28,128(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 128, ctx.r28.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x824813FC;'), 0, 'r31', None, ('loc_824813B8_sib_skip:\n', ('\t// addi r3,r1,128', '\tctx.r3.s64 = ctx.r1.s64 + 128;', '\t// bl 0x8248ba00', '\tctx.lr = 0x8248171C;', '\tsub_8248BA00(ctx, base);'), 0), None),
    ('sub_824813B8', 125, 'sub_824813B8+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x824814CC;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_824813B8_sib_skip:\n', ('\t// addi r3,r1,128', '\tctx.r3.s64 = ctx.r1.s64 + 128;', '\t// bl 0x8248ba00', '\tctx.lr = 0x8248171C;', '\tsub_8248BA00(ctx, base);'), 0), None),
    ('sub_8247BF90', 126, 'sub_8247BF90+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247BFC8;'), 0, 'r31', None, ('loc_8247BF90_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_824829A0', 127, 'sub_824829A0+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x824829D8;'), 0, 'r31', None, ('loc_824829A0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82460748', 128, 'sub_82460748+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8246077C;'), 0, 'r31', None, ('loc_82460748_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82482AF8', 134, 'sub_82482AF8+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82482B30;'), 0, 'r31', None, ('loc_82482AF8_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_824861F8', 138, 'sub_824861F8+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8248622C;'), 0, 'r31', None, ('loc_824861F8_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_824861F8', 138, 'sub_824861F8+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x824862E0;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_824861F8_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247C240', 150, 'sub_8247C240+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247C278;'), 0, 'r31', None, ('loc_8247C240_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247B930', 16, 'sub_8247B930+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247B968;'), 0, 'r31', None, ('loc_8247B930_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247B088', 162, 'sub_8247B088+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247B0C0;'), 0, 'r31', None, ('loc_8247B088_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82475F38', 164, 'sub_82475F38+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82475F70;'), 0, 'r31', None, ('loc_82475F38_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82475F38', 164, 'sub_82475F38+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82476024;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82475F38_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8246DD58', 165, 'sub_8246DD58+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8246DD94;'), 0, 'r31', None, ('loc_8246DD58_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247F030', 165, 'sub_8247F030+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247F06C;'), 0, 'r31', None, ('loc_8247F030_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247B590', 170, 'sub_8247B590+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r10,r11,-11828', '\tctx.r10.s64 = r11.s64 + -11828;', '\t// stw r10,104(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 104, ctx.r10.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247B5C8;'), 0, 'r31', None, ('loc_8247B590_sib_skip:\n', ('\t// addi r3,r1,104', '\tctx.r3.s64 = ctx.r1.s64 + 104;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247C0E8', 173, 'sub_8247C0E8+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247C120;'), 0, 'r31', None, ('loc_8247C0E8_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82475638', 175, 'sub_82475638+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82475670;'), 0, 'r31', None, ('loc_82475638_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82475638', 175, 'sub_82475638+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82475724;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82475638_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82476150', 176, 'sub_82476150+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82476188;'), 0, 'r31', None, ('loc_82476150_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82476150', 176, 'sub_82476150+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247623C;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82476150_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247B1E0', 178, 'sub_8247B1E0+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247B21C;'), 0, 'r31', None, ('loc_8247B1E0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247E088', 2, 'sub_8247E088+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247E0C0;'), 0, 'r31', None, ('loc_8247E088_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247E088', 2, 'sub_8247E088+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247E174;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_8247E088_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82475A78', 20, 'sub_82475A78+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82475AB0;'), 0, 'r31', None, ('loc_82475A78_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82475A78', 20, 'sub_82475A78+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82475B64;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82475A78_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82480920', 26, 'sub_82480920+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82480960;'), 0, 'r31', None, ('loc_82480920_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_824798D0', 35, 'sub_824798D0+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247990C;'), 0, 'r31', None, ('loc_824798D0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_824798D0', 35, 'sub_824798D0+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x824799C0;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_824798D0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82479AF0', 38, 'sub_82479AF0+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82479B28;'), 0, 'r31', None, ('loc_82479AF0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82479AF0', 38, 'sub_82479AF0+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82479BDC;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82479AF0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247C7A0', 39, 'sub_8247C7A0+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247C7D8;'), 0, 'r31', None, ('loc_8247C7A0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82475858', 44, 'sub_82475858+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82475890;'), 0, 'r31', None, ('loc_82475858_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82475858', 44, 'sub_82475858+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82475944;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82475858_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_824852C0', 46, 'sub_824852C0+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x824852FC;'), 0, 'r31', None, ('loc_824852C0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247AC80', 48, 'sub_8247AC80+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247ACB4;'), 0, 'r31', None, ('loc_8247AC80_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247C398', 54, 'sub_8247C398+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247C3D0;'), 0, 'r31', None, ('loc_8247C398_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82482DA8', 6, 'sub_82482DA8+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82482DE0;'), 0, 'r31', None, ('loc_82482DA8_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82478850', 61, 'sub_82478850+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r28,r11,-11828', '\tctx.r28.s64 = r11.s64 + -11828;', '\t// stw r28,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r28.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82478888;'), 0, 'r31', None, ('loc_82478850_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82478850', 61, 'sub_82478850+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247893C;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82478850_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247F190', 67, 'sub_8247F190+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247F1C8;'), 0, 'r31', None, ('loc_8247F190_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_824794A0', 71, 'sub_824794A0+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x824794D4;'), 0, 'r31', None, ('loc_824794A0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_824794A0', 71, 'sub_824794A0+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82479588;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_824794A0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247AF30', 90, 'sub_8247AF30+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r30,r11,-11828', '\tctx.r30.s64 = r11.s64 + -11828;', '\t// stw r30,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r30.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247AF68;'), 0, 'r31', None, ('loc_8247AF30_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82479D10', 92, 'sub_82479D10+SIB1', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// addi r29,r11,-11828', '\tctx.r29.s64 = r11.s64 + -11828;', '\t// stw r29,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r29.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82479D48;'), 0, 'r31', None, ('loc_82479D10_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_82479D10', 92, 'sub_82479D10+SIB2', ('\t// lwz r3,0(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82479DFC;', '\tsub_82459F10(ctx, base);', '\t// lwz r11,48(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 48);'), 0, 'r31', None, ('loc_82479D10_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8246FFB0', 37, 'sub_8246FFB0+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246FFC8;', '\tsub_82459F10(ctx, base);'), 3, None, None, ('loc_8246FFB0_r25_skip:\n', ('\t// bne cr6,0x8247007c', '\tif (!cr6.eq) goto loc_8247007C;'), 2), '\t// GUARD_R25 sub_8246FFB0+59F10: 59F10 devuelve 0 si su Alloc(56)\n\t// fallo; el deref `lwz r11,48(r3)` leeria [0+48] -> SIGSEGV en\n\t// base+48. La region saltada [llamada, bne) es recta (sin ramas)\n\t// y su unico efecto observable es r31=0 y [r1+96]=[r1+100]=0\n\t// (li r31,0 + 2 stores); el sufijo [9011,9095] solo usa r31 como\n\t// valor almacenado (11x stw r31,XX(r1)) y carga [r1+96] en 9057\n\t// (r4=0 en el camino cero). El snippet replica ese estado exacto\n\t// y salta a loc_8246FFB0_r25_skip (fall-through del bne).\n\tif (ctx.r3.u32 == 0) {\n\t\tctx.r31.s64 = 0;\n\t\tREX_STORE_U32(ctx.r1.u32 + 96, 0);\n\t\tREX_STORE_U32(ctx.r1.u32 + 100, 0);\n\t\tgoto loc_8246FFB0_r25_skip;\n\t}\n'),
]

R25_IDS = {t[2] for t in TARGETS_R25}


def _r25_comment(tag):
    """Comentario de una linea para el bloque R25 (familia SIB)."""
    return ("getter lazy devuelve 0 si su Alloc falla; la carga "
            "`lwz r3,0(r31)` leeria [0+0] -> SIGSEGV en base+0")


def _r25_snippet(tag, reg, skip):
    return ("\t// %s %s: %s\n"
            "\tif (ctx.%s.u32 == 0) goto %s;\n"
            % (R25_MARKER, tag, _r25_comment(tag), reg, skip))


R26_MARKER = "GUARD_R26"

# RONDA 26 (A2): los 34 NO-CHECK crash-(iii) diferidos de R25 + 885A8 +
# getters +156 (func, file_no, tag, anchor_lines, insert_after,
# check_reg, skip, new_label, custom). Mismo formato y misma semantica
# que TARGETS_R24/R25 (Fase 2d/2e).
# 29 NO-CHECK (guardia tras la llamada 59F10, ancla de 3 lineas, etiqueta
# nueva en el epilogo; auditoria de sufijo d_analyze26.py con propagacion
# de stale a traves de `mr` -- leccion C4D70: un `mr r4,r31` en la cola
# puede alimentar un setter con un valor distinto al del camino normal):
# 23 standard (epilogo o dtor-8BA00), 4 custom con replica `mr r3,rXX`
# (la funcion devuelve `this`: 67508/r30, 67C10/r29, 67938/r30, 691A0/r31),
# C9DA8 standard (devuelve 0 = valor del camino 9FA0, el llamador lo
# maneja con `cmpwi r3,0`), C4D70:11183 standard a etiqueta EXISTENTE
# loc_824C4DF0 (SetState(1): el camino de fallo disenado de la funcion;
# la R24 ya salta ahi con r31==1, y el original tambien: FBB0==0, +156==0
# y 13AD8==0 van a DF0 con r31==1; replicar r31=4 seria INCORRECTO).
# 1 callee 7F4C8 (entry, etiqueta existente loc_8247F5EC: `this`==0 del
# llamador 85428:10898; el `lwz r3,52(r3)` leeria [0+52]).
# 3 contenedor +156 (check tras la carga `lwz rX,156(rY)`: el elemento de
# tabla puede llegar con +156==0 y el getter 3A728 leeria [0+20];
# C8600/C8770 saltan a su camino not-ready existente (devuelve 0),
# CA8B0 a etiqueta nueva en el epilogo; .184/.98 ya tienen guardia R15
# before-load que crea +156, y los 5 callees downstream comprueban r4==0
# antes de dereferenciarlo -- ver evidence-a2.md R26).
# 1 custom 885A8 (replica `mr r3,r31`: 88668 devuelve `this`).
# Simple-B2 (R26, no es tag nuevo): el custom B2 de TARGETS_R24 se
# reemplaza por `if (ctx.r29.u32 == 0) goto loc_82459F98;` (r29 ES el
# holder en ese punto; la recarga vieja via *(r3+52) solo era correcta
# en los caminos Alloc). Todos los snippets sin backslashes (run #46).
TARGETS_R26 = [
    ('sub_8245A290', 60, 'sub_8245A290+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245A320;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245A290_r26_skip:\n', ('\t// addi r1,r1,112', '\tctx.r1.s64 = ctx.r1.s64 + 112;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8245A380', 18, 'sub_8245A380+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245A410;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245A380_r26_skip:\n', ('\t// addi r1,r1,192', '\tctx.r1.s64 = ctx.r1.s64 + 192;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8245BC50', 3, 'sub_8245BC50+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245BC60;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245BC50_r26_skip:\n', ('\t// addi r1,r1,96', '\tctx.r1.s64 = ctx.r1.s64 + 96;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// blr ', '\treturn;', '}'), 0), None),
    ('sub_8245D0B0', 52, 'sub_8245D0B0+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245D144;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245D0B0_r26_skip:\n', ('\t// addi r1,r1,288', '\tctx.r1.s64 = ctx.r1.s64 + 288;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8245D328', 189, 'sub_8245D328+59F10A', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245D440;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245D328_r26_skip:\n', ('\t// addi r1,r1,288', '\tctx.r1.s64 = ctx.r1.s64 + 288;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8245D328', 189, 'sub_8245D328+59F10B', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245D470;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245D328_r26_skip:\n', ('\t// addi r1,r1,288', '\tctx.r1.s64 = ctx.r1.s64 + 288;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8245DA58', 161, 'sub_8245DA58+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8245DB44;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8245DA58_r26_skip:\n', ('\t// addi r1,r1,464', '\tctx.r1.s64 = ctx.r1.s64 + 464;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82467508', 146, 'sub_82467508+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82467584;', '\tsub_82459F10(ctx, base);'), 3, None, None, ('loc_82467508_r26_skip:\n', ('\t// addi r1,r1,416', '\tctx.r1.s64 = ctx.r1.s64 + 416;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), '\t// GUARD_R26 sub_82467508+59F10: la funcion devuelve `this` (mr r3,r30 antes del\n\t// return, r30 = r3 de entrada, no escrito en la region saltada);\n\t// devolver 0 mentiria al llamador (que espera `this`). El snippet\n\t// replica ese `mr r3,r30` antes de saltar al epilogo.\n\tif (ctx.r3.u32 == 0) {\n\t\tctx.r3.u64 = ctx.r30.u64;\n\t\tgoto loc_82467508_r26_skip;\n\t}\n'),
    ('sub_82467938', 62, 'sub_82467938+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82467960;', '\tsub_82459F10(ctx, base);'), 3, None, None, ('loc_82467938_r26_skip:\n', ('\t// addi r1,r1,432', '\tctx.r1.s64 = ctx.r1.s64 + 432;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), '\t// GUARD_R26 sub_82467938+59F10: la funcion devuelve `this` (mr r3,r30 antes del\n\t// return, r30 = r3 de entrada, no escrito en la region saltada);\n\t// devolver 0 mentiria al llamador (que espera `this`). El snippet\n\t// replica ese `mr r3,r30` antes de saltar al epilogo.\n\tif (ctx.r3.u32 == 0) {\n\t\tctx.r3.u64 = ctx.r30.u64;\n\t\tgoto loc_82467938_r26_skip;\n\t}\n'),
    ('sub_82467C10', 40, 'sub_82467C10+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82467C38;', '\tsub_82459F10(ctx, base);'), 3, None, None, ('loc_82467C10_r26_skip:\n', ('\t// addi r1,r1,432', '\tctx.r1.s64 = ctx.r1.s64 + 432;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), '\t// GUARD_R26 sub_82467C10+59F10: la funcion devuelve `this` (mr r3,r29 antes del\n\t// return, r29 = r3 de entrada, no escrito en la region saltada);\n\t// devolver 0 mentiria al llamador (que espera `this`). El snippet\n\t// replica ese `mr r3,r29` antes de saltar al epilogo.\n\tif (ctx.r3.u32 == 0) {\n\t\tctx.r3.u64 = ctx.r29.u64;\n\t\tgoto loc_82467C10_r26_skip;\n\t}\n'),
    ('sub_824691A0', 63, 'sub_824691A0+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824693F4;', '\tsub_82459F10(ctx, base);'), 3, None, None, ('loc_824691A0_r26_skip:\n', ('\t// addi r1,r1,240', '\tctx.r1.s64 = ctx.r1.s64 + 240;', '\t// b 0x82a36538', '\t__restgprlr_24(ctx, base);', '\treturn;', '}'), 0), '\t// GUARD_R26 sub_824691A0+59F10: la funcion devuelve `this` (mr r3,r31 antes del\n\t// return, r31 = r3 de entrada, no escrito en la region saltada);\n\t// devolver 0 mentiria al llamador (que espera `this`). El snippet\n\t// replica ese `mr r3,r31` antes de saltar al epilogo.\n\tif (ctx.r3.u32 == 0) {\n\t\tctx.r3.u64 = ctx.r31.u64;\n\t\tgoto loc_824691A0_r26_skip;\n\t}\n'),
    ('sub_8246C0E8', 88, 'sub_8246C0E8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246C310;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246C0E8_r26_skip:\n', ('\t// addi r1,r1,656', '\tctx.r1.s64 = ctx.r1.s64 + 656;', '\t// b 0x82a36544', '\t__restgprlr_27(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8246C508', 3, 'sub_8246C508+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246C7C4;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246C508_r26_skip:\n', ('\t// addi r1,r1,816', '\tctx.r1.s64 = ctx.r1.s64 + 816;', '\t// b 0x82a36544', '\t__restgprlr_27(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8246C998', 102, 'sub_8246C998+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246CBF8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246C998_r26_skip:\n', ('\t// addi r1,r1,576', '\tctx.r1.s64 = ctx.r1.s64 + 576;', '\t// b 0x82a36544', '\t__restgprlr_27(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8246CE08', 80, 'sub_8246CE08+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246D05C;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246CE08_r26_skip:\n', ('\t// addi r1,r1,544', '\tctx.r1.s64 = ctx.r1.s64 + 544;', '\t// b 0x82a36544', '\t__restgprlr_27(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8246E950', 136, 'sub_8246E950+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8246ECE0;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8246E950_r26_skip:\n', ('\t// addi r1,r1,848', '\tctx.r1.s64 = ctx.r1.s64 + 848;', '\t// b 0x82a36544', '\t__restgprlr_27(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82470490', 168, 'sub_82470490+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82470728;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82470490_r26_skip:\n', ('\t// addi r1,r1,848', '\tctx.r1.s64 = ctx.r1.s64 + 848;', '\t// b 0x82a36544', '\t__restgprlr_27(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8247A160', 89, 'sub_8247A160+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247A4D8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8247A160_r26_skip:\n', ('\t// addi r1,r1,1008', '\tctx.r1.s64 = ctx.r1.s64 + 1008;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8247E918', 22, 'sub_8247E918+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247ECE0;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8247E918_r26_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00', '\tctx.lr = 0x8247ED98;', '\tsub_8248BA00(ctx, base);'), 0), None),
    ('sub_824849A8', 87, 'sub_824849A8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82484D14;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_824849A8_r26_skip:\n', ('\t// addi r1,r1,768', '\tctx.r1.s64 = ctx.r1.s64 + 768;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82485428', 93, 'sub_82485428+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824854CC;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82485428_r26_skip:\n', ('\t// addi r1,r1,224', '\tctx.r1.s64 = ctx.r1.s64 + 224;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), '\t// GUARD_R26 sub_82485428+59F10: 59F10 devolvio 0 (lazy *(r30+136)\n\t// nulo); el slot 128 de pila ya tiene una string en [r1+132] (copia\n\t// via 12398 de [r29+28]) que el camino de skip dejaria sin liberar\n\t// (leak: un buffer por llamada mientras lazy==0; el objeto de slot\n\t// 128 es prestado, refcount [r1+136]==0, init). Se llama al dtor\n\t// 8BA00: con refcount 0 salta el dtor virtual y 11F20 libera la\n\t// string de [r3+4]; luego se salta al epilogo. No se puede saltar\n\t// al dtor y seguir la cola (r29 reescrito en la region saltada;\n\t// 9DA60 leeria [r30+156] stale). Leak fix R31 (migracion 0e).\n\tif (ctx.r3.u32 == 0) {\n\t\t// bl 0x8248ba00\n\t\tctx.r3.s64 = ctx.r1.s64 + 128;\n\t\tctx.lr = 0x824854CC;\n\t\tsub_8248BA00(ctx, base);\n\t\tctx.r3.s64 = 0;\n\t\tgoto loc_82485428_r26_skip;\n\t}\n'),
    ('sub_82485D98', 34, 'sub_82485D98+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82486014;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82485D98_r26_skip:\n', ('\t// addi r1,r1,736', '\tctx.r1.s64 = ctx.r1.s64 + 736;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82487220', 135, 'sub_82487220+59F10A', ('\t// bl 0x82459f10', '\tctx.lr = 0x824872B0;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82487220_r26_skip:\n', ('\t// addi r1,r1,304', '\tctx.r1.s64 = ctx.r1.s64 + 304;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82487220', 135, 'sub_82487220+59F10B', ('\t// bl 0x82459f10', '\tctx.lr = 0x82487378;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82487220_r26_skip:\n', ('\t// addi r1,r1,304', '\tctx.r1.s64 = ctx.r1.s64 + 304;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82488148', 174, 'sub_82488148+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82488274;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_82488148_r26_skip:\n', ('\t// addi r1,r1,192', '\tctx.r1.s64 = ctx.r1.s64 + 192;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_824C4D70', 32, 'sub_824C4D70+59F10B', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C4DD8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', 'loc_824C4DF0', None, None),
    ('sub_824C74F0', 83, 'sub_824C74F0+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C7510;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_824C74F0_r26_skip:\n', ('\t// addi r1,r1,384', '\tctx.r1.s64 = ctx.r1.s64 + 384;', '\t// b 0x82a36534', '\t__restgprlr_23(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_824C7AB8', 76, 'sub_824C7AB8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C7AD8;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_824C7AB8_r26_skip:\n', ('\t// addi r1,r1,128', '\tctx.r1.s64 = ctx.r1.s64 + 128;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r30,-24(r1)', '\tctx.r30.u64 = REX_LOAD_U64(ctx.r1.u32 + -24);', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), None),
    ('sub_824C9DA8', 128, 'sub_824C9DA8+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824C9F00;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_824C9DA8_r26_skip:\n', ('\t// addi r1,r1,240', '\tctx.r1.s64 = ctx.r1.s64 + 240;', '\t// b 0x82a3653c', '\t__restgprlr_25(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8247F4C8', 110, 'sub_8247F4C8+this-ENTRY', ('\t// mr r30,r3', '\tctx.r30.u64 = ctx.r3.u64;', '\t// lwz r3,52(r3)'), 2, 'r3', 'loc_8247F5EC', None, None),
    ('sub_824C8600', 154, 'sub_824C8600+156', ('\t// lwz r29,156(r5)', '\tctx.r29.u64 = REX_LOAD_U32(ctx.r5.u32 + 156);'), 2, 'r29', 'loc_824C8764', None, None),
    ('sub_824C8770', 20, 'sub_824C8770+156', ('\t// lwz r30,156(r6)', '\tctx.r30.u64 = REX_LOAD_U32(ctx.r6.u32 + 156);'), 2, 'r30', 'loc_824C8820', None, None),
    ('sub_824CA8B0', 164, 'sub_824CA8B0+156', ('\t// lwz r30,156(r5)', '\tctx.r30.u64 = REX_LOAD_U32(ctx.r5.u32 + 156);'), 2, 'r30', None, ('loc_824CA8B0_r26_skip:\n', ('\t// addi r1,r1,176', '\tctx.r1.s64 = ctx.r1.s64 + 176;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82488668', 53, 'sub_82488668+59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x8248868C;', '\tsub_82459F10(ctx, base);'), 3, None, None, ('loc_82488668_r26_skip:\n', ('\t// addi r1,r1,112', '\tctx.r1.s64 = ctx.r1.s64 + 112;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r30,-24(r1)', '\tctx.r30.u64 = REX_LOAD_U64(ctx.r1.u32 + -24);', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), '\t// GUARD_R26 sub_82488668+59F10: 59F10 devuelve 0 si su Alloc falla; la llamada\n\t// 885A8 (10605) recibe ese 0 en r4 y lo dereferencia. La region\n\t// saltada [10599,10609] son solo movimientos + la llamada 885A8\n\t// (sin stores ni construcciones). 88668 devuelve `this` (mr r3,r31\n\t// en 10609; r31 = r3 de entrada, no escrito en la region); el\n\t// snippet replica ese `mr r3,r31` antes de saltar al epilogo.\n\tif (ctx.r3.u32 == 0) {\n\t\tctx.r3.u64 = ctx.r31.u64;\n\t\tgoto loc_82488668_r26_skip;\n\t}\n'),
]

R26_IDS = {t[2] for t in TARGETS_R26}


def _r26_comment(tag):
    """Comentario de una linea para el bloque R26 (por familia)."""
    if "+156" in tag:
        return ("el contenedor +156 (elemento de tabla, screen-class) puede "
                "ser 0; el getter 3A728 leeria [0+20] -> SIGSEGV en base+20")
    if tag.endswith("this-ENTRY"):
        return ("7F4C8 recibe `this`==0 del llamador 85428 (59F10 devolvio "
                "0); el `lwz r3,52(r3)` leeria [0+52] -> SIGSEGV en base+52")
    return ("59F10 devuelve 0 si su Alloc falla; el uso de r3 aguas abajo "
            "(deref directo o pass-through a 0DBA0/34AE0/34B68/74328) leeria "
            "[0+N] -> SIGSEGV (crash-(iii) NO-CHECK)")


def _r26_snippet(tag, reg, skip):
    return ("\t// %s %s: %s\n"
            "\tif (ctx.%s.u32 == 0) goto %s;\n"
            % (R26_MARKER, tag, _r26_comment(tag), reg, skip))


R27_MARKER = "GUARD_R27"

# RONDA 27 (A2): 28 sitios crash-(i)/(ii) nuevos (func, file_no, tag,
# anchor_lines, insert_after, check_reg, skip, new_label, custom). Mismo
# formato y misma semantica que TARGETS_R24/R25/R26 (Fase 2d/2e/2f).
# 25 arg-+136 59F10 (guardia tras la carga `lwz r3,136(rX)`: el ctor deja
# el lazy en 0 cuando su Alloc(24) falla y la primera instruccion de
# 59F10 `lwz r11,4(r3)` leeria [0+4] -> SIGSEGV en base+4, crash-(i);
# ancla = bloque contiguo carga..llamada, insert_after=2, salto al
# epilogo: etiqueta R26 reutilizada si su ancla == el epilogo
# elegido, si no etiqueta nueva `loc_<func>_r27_skip`; auditoria de
# sufijo d_analyze27.py con propagacion de stale a traves de `mr`,
# veneno {r3} desde la carga).
# 2 arg-+136 getters 3A728 (84348, 82F00: el getter recibe `this`==0 y
# su primera carga `lwz r11,20(r3)` leeria [0+20]; 87838 refutado: su
# MT Guard-A domina la carga).
# 1 ret-61508 (61A00:10171, 2a llamada: 61508 devuelve 0 si su Alloc(32)
# falla y 29538 dereferencia [r3+16]/[r3+28]; forma standard post-llamada).
# 1 custom 691A0 (replica `mr r3,r31`: 691A0 devuelve `this`; salta a la
# etiqueta R26 existente loc_824691A0_r26_skip).
# Leaks de slots en el camino de skip: de una sola vez, documentados por
# sitio en evidence-a2.md R27 (misma semantica que R26).
# Simple-B2: NO SE TOCA (R26, ya correcto en el WC).
TARGETS_R27 = [
    ('sub_8245A0E8', 69, 'sub_8245A0E8+ARG136', ('\t// lwz r3,136(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245A118;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_8245A0E8_r27_skip:\n', ('\t// addi r1,r1,224', '\tctx.r1.s64 = ctx.r1.s64 + 224;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r30,-24(r1)', '\tctx.r30.u64 = REX_LOAD_U64(ctx.r1.u32 + -24);', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), None),
    ('sub_8245A240', 56, 'sub_8245A240+ARG136', ('\t// lwz r3,136(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245A258;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_8245A240_r27_skip:\n', ('\t// addi r1,r1,208', '\tctx.r1.s64 = ctx.r1.s64 + 208;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), None),
    ('sub_8245A290', 60, 'sub_8245A290+ARG136', ('\t// lwz r3,136(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245A320;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_8245A290_r26_skip', None, None),
    ('sub_8245A380', 18, 'sub_8245A380+ARG136', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// stw r10,116(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 116, ctx.r10.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245A410;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_8245A380_r26_skip', None, None),
    ('sub_8245BC80', 26, 'sub_8245BC80+ARG136A', ('\t// lwz r3,136(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245BC98;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_8245BC80_r27_skip:\n', ('\t// addi r1,r1,160', '\tctx.r1.s64 = ctx.r1.s64 + 160;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8245BC80', 26, 'sub_8245BC80+ARG136B', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245BD50;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_8245BC80_r27_skip:\n', ('\t// addi r1,r1,160', '\tctx.r1.s64 = ctx.r1.s64 + 160;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8245D0B0', 52, 'sub_8245D0B0+ARG136', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245D144;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_8245D0B0_r26_skip', None, None),
    ('sub_8245D328', 189, 'sub_8245D328+ARG136A', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245D39C;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_8245D328_r26_skip', None, None),
    ('sub_8245D328', 189, 'sub_8245D328+ARG136B', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245D440;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_8245D328_r26_skip', None, None),
    ('sub_8245D328', 189, 'sub_8245D328+ARG136C', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245D470;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_8245D328_r26_skip', None, None),
    ('sub_8245D6E0', 122, 'sub_8245D6E0+ARG136A', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245D754;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_8245D6E0_r27_skip:\n', ('\t// addi r1,r1,176', '\tctx.r1.s64 = ctx.r1.s64 + 176;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8245D6E0', 122, 'sub_8245D6E0+ARG136B', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245D7F8;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_8245D6E0_r27_skip:\n', ('\t// addi r1,r1,176', '\tctx.r1.s64 = ctx.r1.s64 + 176;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8245DA58', 161, 'sub_8245DA58+ARG136A', ('\t// lwz r3,136(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 136);', '\t// lwz r10,-26272(r11)', '\tctx.r10.u64 = REX_LOAD_U32(r11.u32 + -26272);', '\t// stw r10,416(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 416, ctx.r10.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245DA7C;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_8245DA58_r26_skip', None, None),
    ('sub_8245DA58', 161, 'sub_8245DA58+ARG136B', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245DB44;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_8245DA58_r26_skip', None, None),
    ('sub_8245F1D0', 181, 'sub_8245F1D0+ARG136A', ('\t// lwz r3,136(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245F1E8;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_8245F1D0_r27_skip:\n', ('\t// addi r1,r1,272', '\tctx.r1.s64 = ctx.r1.s64 + 272;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8245F1D0', 181, 'sub_8245F1D0+ARG136B', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245F2A0;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_8245F1D0_r27_skip:\n', ('\t// addi r1,r1,272', '\tctx.r1.s64 = ctx.r1.s64 + 272;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82461A00', 109, 'sub_82461A00+ARG136', ('\t// lwz r3,136(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 136);', '\t// lwz r10,-26272(r11)', '\tctx.r10.u64 = REX_LOAD_U32(r11.u32 + -26272);', '\t// stw r10,380(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 380, ctx.r10.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x82461A24;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_82461A00_r27_skip:\n', ('\t// addi r1,r1,416', '\tctx.r1.s64 = ctx.r1.s64 + 416;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82461A00', 109, 'sub_82461A00+61508B#2', ('\t// bl 0x82461508', '\tctx.lr = 0x82461BE0;', '\tsub_82461508(ctx, base);'), 3, 'r3', None, ('loc_82461A00_r27_skip:\n', ('\t// addi r1,r1,416', '\tctx.r1.s64 = ctx.r1.s64 + 416;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8246D868', 43, 'sub_8246D868+ARG136', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8246D948;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_8246D868_r27_skip:\n', ('\t// addi r1,r1,816', '\tctx.r1.s64 = ctx.r1.s64 + 816;', '\t// b 0x82a36548', '\t__restgprlr_28(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8246FFB0', 37, 'sub_8246FFB0+ARG136', ('\t// lwz r3,136(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8246FFC8;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_8246FFB0_r27_skip:\n', ('\t// addi r1,r1,320', '\tctx.r1.s64 = ctx.r1.s64 + 320;', '\t// b 0x82a36540', '\t__restgprlr_26(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82482F00', 57, 'sub_82482F00+ARG136-GET', ('\t// lwz r3,136(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 136);', '\t// mr r26,r31', '\tctx.r26.u64 = ctx.r31.u64;', '\t// stw r31,80(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 80, ctx.r31.u32);', '\t// bl 0x8243a728', '\tctx.lr = 0x82482F24;', '\tsub_8243A728(ctx, base);'), 2, 'r3', None, ('loc_82482F00_r27_skip:\n', ('\t// addi r1,r1,192', '\tctx.r1.s64 = ctx.r1.s64 + 192;', '\t// b 0x82a36540', '\t__restgprlr_26(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82484348', 137, 'sub_82484348+ARG136-GET', ('\t// lwz r3,136(r27)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r27.u32 + 136);', '\t// bl 0x8243a728', '\tctx.lr = 0x824844DC;', '\tsub_8243A728(ctx, base);'), 2, 'r3', None, ('loc_82484348_r27_skip:\n', ('\t// addi r1,r1,224', '\tctx.r1.s64 = ctx.r1.s64 + 224;', '\t// b 0x82a36544', '\t__restgprlr_27(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_82485428', 93, 'sub_82485428+ARG136A', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x824854CC;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_82485428_r26_skip', None, '\t// GUARD_R27 sub_82485428+ARG136A: *(r30+136) es 0 (lazy nulo); el slot 128 de pila ya tiene una string en [r1+132] (copia\n\t// via 12398 de [r29+28]) que el camino de skip dejaria sin liberar\n\t// (leak: un buffer por llamada mientras lazy==0; el objeto de slot\n\t// 128 es prestado, refcount [r1+136]==0, init). Se llama al dtor\n\t// 8BA00: con refcount 0 salta el dtor virtual y 11F20 libera la\n\t// string de [r3+4]; luego se salta al epilogo. No se puede saltar\n\t// al dtor y seguir la cola (r29 reescrito en la region saltada;\n\t// 9DA60 leeria [r30+156] stale). Leak fix R31 (migracion 0e).\n\tif (ctx.r3.u32 == 0) {\n\t\t// bl 0x8248ba00\n\t\tctx.r3.s64 = ctx.r1.s64 + 128;\n\t\tctx.lr = 0x824854C8;\n\t\tsub_8248BA00(ctx, base);\n\t\tctx.r3.s64 = 0;\n\t\tgoto loc_82485428_r26_skip;\n\t}\n'),
    ('sub_82485428', 93, 'sub_82485428+ARG136B', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x8248553C;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_82485428_r26_skip', None, None),
    ('sub_82487220', 135, 'sub_82487220+ARG136A', ('\t// lwz r3,136(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 136);', '\t// stw r10,116(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 116, ctx.r10.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x824872B0;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_82487220_r26_skip', None, None),
    ('sub_82487220', 135, 'sub_82487220+ARG136B', ('\t// lwz r3,136(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x82487378;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_82487220_r26_skip', None, None),
    ('sub_82488148', 174, 'sub_82488148+ARG136', ('\t// lwz r3,136(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x82488274;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_82488148_r26_skip', None, None),
    ('sub_824691A0', 63, 'sub_824691A0+ARG136', ('\t// lwz r3,136(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 136);', '\t// bl 0x82459f10', '\tctx.lr = 0x824693F4;', '\tsub_82459F10(ctx, base);'), 2, None, 'loc_824691A0_r26_skip', None, '\t// GUARD_R27 sub_824691A0+ARG136: 59F10 recibe `this`==0 ([r31+136]==0, el ctor\n\t// dejo el lazy en 0 cuando su Alloc(24) fallo); su primera\n\t// instruccion `lwz r11,4(r3)` leeria [0+4] -> SIGSEGV en base+4\n\t// (crash-(i)). 691A0 devuelve `this` (mr r3,r31 en 9860; r31 = r3\n\t// de entrada, unico escritor en [9860,10251)); el snippet replica\n\t// ese `mr r3,r31` antes de saltar al epilogo R26.\n\tif (ctx.r3.u32 == 0) {\n\t\tctx.r3.u64 = ctx.r31.u64;\n\t\tgoto loc_824691A0_r26_skip;\n\t}\n'),
]

R27_IDS = {t[2] for t in TARGETS_R27}


def _r27_comment(tag):
    """Comentario de una linea para el bloque R27 (por familia)."""
    if tag.endswith("ARG136-GET"):
        return ("el getter 3A728 recibe `this`==0 ([X+136]==0, el ctor "
                "dejo el lazy en 0 cuando su Alloc(24) fallo); su primera "
                "carga `lwz r11,20(r3)` leeria [0+20] -> SIGSEGV en base+20 "
                "(crash-(i))")
    if "+61508B" in tag:
        return ("61508 devuelve 0 si su Alloc(32) falla; 29538 dereferencia "
                "[r3+16]/[r3+28] -> SIGSEGV en base+16 (crash-(ii))")
    return ("59F10 recibe `this`==0 ([X+136]==0, el ctor dejo el lazy en "
            "0 cuando su Alloc(24) fallo); su primera instruccion "
            "`lwz r11,4(r3)` leeria [0+4] -> SIGSEGV en base+4 (crash-(i))")


def _r27_snippet(tag, reg, skip):
    return ("\t// %s %s: %s\n"
            "\tif (ctx.%s.u32 == 0) goto %s;\n"
            % (R27_MARKER, tag, _r27_comment(tag), reg, skip))


R28_MARKER = "GUARD_R28"

# RONDA 28 (A2): 13 sitios crash-(i) nuevos (func, file_no, tag,
# anchor_lines, insert_after, check_reg, skip, new_label, custom). Mismo
# formato y misma semantica que TARGETS_R24/R25/R26/R27 (Fase 2d/2e/2f/2g).
# 3 arg-+152 59F10 (5BBF8, 5BE78, 5E538: guardia tras la carga
# `lwz r3,152(rX)`: el ctor deja el lazy en 0 cuando su Alloc falla y la
# primera instruccion de 59F10 `lwz r11,4(r3)` leeria [0+4] -> SIGSEGV
# en base+4, crash-(i); salto a la etiqueta R24 existente del mismo
# sitio -- misma semantica que la guardia R24 de ret: continuar el
# cuerpo con r3==0).
# 1 arg-+172 59F10 (86878: misma premisa +172; su etiqueta R24 fallo la
# auditoria -- tail-branch-past-sufend + stale-cond + slot-load-unevidenced
# -- y salta al epilogo con etiqueta nueva `loc_82486878_r28_skip`).
# 9 SIB (contenedor en r30/r28/r26, familia R22/R25: el contenedor llega
# 0 por un Alloc fallido en un getter hermano aguas arriba; guardia ANTES
# de la carga `lwz r3,0(rX)`, salto a `loc_<func>_sib_skip` en el ancla de
# prep del ultimo dtor 8BA00; SIB1 = ancla 8 lineas con addi/stw, SIB3 =
# ancla 4 lineas carga directa a bl).
# Leaks de slots en el camino de skip: de una sola vez, documentados por
# sitio en evidence-a2.md R28 (misma semantica que R26/R27).
# Simple-B2: NO SE TOCA (R27, ya correcto en el WC).
# Parche al analizador (d_analyze28.py, solo R28): un `crN.compare` con
# operandos limpios saca el cr de `stale` -- R27 nunca lo hacia y todo
# `if (crN...)` tras un compare en-cola salia stale-cond aunque el
# compare acabara de escribirlo (5E538: 15/15 falsos positivos
# verificados a mano, compare 2 lineas antes de cada condicion).
TARGETS_R28 = [
    ('sub_8245BBF8', 118, 'sub_8245BBF8+ARG152', ('\t// lwz r3,152(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 152);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245BC14;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_8245BC34', None, None),
    ('sub_8245BE78', 38, 'sub_8245BE78+ARG152', ('\t// lwz r3,152(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 152);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245BE90;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_8245BE78_r24_skip', None, None),
    ('sub_8245E538', 22, 'sub_8245E538+ARG152', ('\t// lwz r3,152(r23)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r23.u32 + 152);', '\t// bl 0x82459f10', '\tctx.lr = 0x8245E5F8;', '\tsub_82459F10(ctx, base);'), 2, 'r3', 'loc_8245E61C', None, None),
    ('sub_82486878', 170, 'sub_82486878+ARG172', ('\t// lwz r3,172(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 172);', '\t// bl 0x82459f10', '\tctx.lr = 0x82486B10;', '\tsub_82459F10(ctx, base);'), 2, 'r3', None, ('loc_82486878_r28_skip:\n', ('\t// addi r1,r1,768', '\tctx.r1.s64 = ctx.r1.s64 + 768;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0), None),
    ('sub_8247B340', 191, 'sub_8247B340+SIB1', ('\t// lwz r3,0(r28)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r28.u32 + 0);', '\t// addi r10,r11,-11828', '\tctx.r10.s64 = r11.s64 + -11828;', '\t// stw r10,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r10.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247B37C;'), 0, 'r28', None, ('loc_8247B340_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00', '\tctx.lr = 0x8247B580;', '\tsub_8248BA00(ctx, base);'), 0), None),
    ('sub_8247BA90', 45, 'sub_8247BA90+SIB3', ('\t// lwz r3,0(r26)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r26.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247BBB4;'), 0, 'r26', None, ('loc_8247BA90_sib_skip:\n', ('\t// addi r3,r1,128', '\tctx.r3.s64 = ctx.r1.s64 + 128;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247BD40', 64, 'sub_8247BD40+SIB3', ('\t// lwz r3,0(r28)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r28.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247BE64;'), 0, 'r28', None, ('loc_8247BD40_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247C4F0', 161, 'sub_8247C4F0+SIB3', ('\t// lwz r3,0(r26)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r26.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247C614;'), 0, 'r26', None, ('loc_8247C4F0_sib_skip:\n', ('\t// addi r3,r1,128', '\tctx.r3.s64 = ctx.r1.s64 + 128;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_8247E918', 22, 'sub_8247E918+SIB1', ('\t// lwz r3,0(r28)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r28.u32 + 0);', '\t// addi r27,r11,-11828', '\tctx.r27.s64 = r11.s64 + -11828;', '\t// stw r27,112(r1)', '\tREX_STORE_U32(ctx.r1.u32 + 112, ctx.r27.u32);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247E954;'), 0, 'r28', None, ('loc_8247E918_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00', '\tctx.lr = 0x8247ED98;', '\tsub_8248BA00(ctx, base);'), 0), None),
    ('sub_8247E918', 22, 'sub_8247E918+SIB3A', ('\t// lwz r3,0(r28)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r28.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247EA24;'), 0, 'r28', None, ('loc_8247E918_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00', '\tctx.lr = 0x8247ED98;', '\tsub_8248BA00(ctx, base);'), 0), None),
    ('sub_8247E918', 22, 'sub_8247E918+SIB3B', ('\t// lwz r3,0(r28)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r28.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x8247ECE0;'), 0, 'r28', None, ('loc_8247E918_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00', '\tctx.lr = 0x8247ED98;', '\tsub_8248BA00(ctx, base);'), 0), None),
    ('sub_824875C0', 148, 'sub_824875C0+SIB3A', ('\t// lwz r3,0(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x82487638;'), 0, 'r30', None, ('loc_824875C0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
    ('sub_824875C0', 148, 'sub_824875C0+SIB3B', ('\t// lwz r3,0(r30)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r30.u32 + 0);', '\t// bl 0x82459f10', '\tctx.lr = 0x824876E8;'), 0, 'r30', None, ('loc_824875C0_sib_skip:\n', ('\t// addi r3,r1,112', '\tctx.r3.s64 = ctx.r1.s64 + 112;', '\t// bl 0x8248ba00'), 0), None),
]

R28_IDS = {t[2] for t in TARGETS_R28}


def _r28_comment(tag):
    """Comentario de una linea para el bloque R28 (por familia)."""
    if "+SIB" in tag:
        return ("el contenedor [rX+0] llega 0 por un Alloc fallido en un "
                "getter hermano aguas arriba; 59F10 leeria [0+4] -> "
                "SIGSEGV en base+4 (crash-(i))")
    off = "152" if "+ARG152" in tag else "172"
    return ("59F10 recibe `this`==0 ([X+%s]==0, el ctor dejo el lazy en "
            "0 cuando su Alloc fallo); su primera instruccion "
            "`lwz r11,4(r3)` leeria [0+4] -> SIGSEGV en base+4 (crash-(i))" % off)


def _r28_snippet(tag, reg, skip):
    return ("\t// %s %s: %s\n"
            "\tif (ctx.%s.u32 == 0) goto %s;\n"
            % (R28_MARKER, tag, _r28_comment(tag), reg, skip))


R30_MARKER = "GUARD_R30"

# RONDA 30 (A2): 16 sitios crash-(i) nuevos, familia GET-CHAIN: el retorno
# de un lazy getter (0 si su Alloc fallo) se pasa sin chequear como `this`
# al siguiente getter, que lee [r3+0]/[r3+4] con r3==0 -> SIGSEGV
# (func, file_no, tag, anchor_lines, insert_after, check_reg, skip,
# new_label, custom). Mismo formato y misma semantica que
# TARGETS_R24/R25/R26/R27/R28 (Fase 2d/2e/2f/2g/2h). Guardia de retorno
# (ret-guard, forma R26): se inserta tras el ancla de 3 lineas de la
# llamada al getter (insert_after=3, check r3).
# 13 GET-CHAIN-A (53538 -> 38A80): 53538 devuelve 0 si su Alloc(8) fallo;
# 38A80 lee [r3+0] -> SIGSEGV en base+0. Salto a la etiqueta EXISTENTE
# de camino-nulo del bucle (la misma a la que salta el chequeo del
# singleton antes de la llamada): misma semantica que el camino-nulo
# original (saltar este item y seguir el bucle con los items restantes).
# La etiqueta del epilogo NO se usa aqui: abortaria el bucle entero.
# 545C0 verificada verbatim (r3==0, r31==0 identicos en ambos caminos);
# las otras 12, por auditoria del analizador + mismo idioma.
# 2 GET-CHAIN-B (139B0 -> 36630): 139B0 devuelve 0 si su Alloc(16)
# fallo; 36630 lee [r3+4] -> SIGSEGV en base+4.
#   - C8940: funcion void, sin `mr r3,rXX` antes del ancla del epilogo;
#     etiqueta nueva `loc_824C8940_r30_skip` en el epilogo-leaf auditado.
#   - C9A60: custom (ningun candidato ok: return-zero -- C9A60 devuelve
#     `this` = r30 y el `mr r3,r30` esta en la region saltada). El custom
#     replica `mr r3,r30` y salta a loc_824C9C18 (etiqueta de fallo del
#     propio codigo, usada por 4+ caminos); r30 es `this` desde la entrada
#     (@11521) y no se reescribe antes del corte.
# Leaks de slots en el camino de skip: de una sola vez, documentados por
# sitio en evidence-a2.md R30 (misma semantica que R26/R27/R28; en
# cadena A son los mismos que el camino-nulo original ya salta).
# OJO (leccion del analizador, R30): `function_returns_value` (a) rompe
# ante una CALL entre `mr r3,rXX` y `return;` -- pero `__restgprlr_` es
# justo esa CALL en toda funcion no-leaf: 54EB8 devuelve r31 (`mr r3,r31`
# antes del epilogo) y el analizador lo marco void, eligiendo el
# epilogo-leaf que saltaba el `mr`. Para 54EB8 se usa la etiqueta
# existente loc_82454F5C (que incluye el `mr r3,r31`), no el epilogo.
# Simple-B2: NO SE TOCA (R27, ya correcto en el WC).
TARGETS_R30 = [
    ('sub_824545C0', 1, 'sub_824545C0+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x824545E8;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_824546C8', None, None),
    ('sub_82454200', 115, 'sub_82454200+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x8245422C;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_8245427C', None, None),
    ('sub_82454F78', 122, 'sub_82454F78+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x82454F98;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_82454FA0', None, None),
    ('sub_82453650', 126, 'sub_82453650+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x82453718;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_82453778', None, None),
    ('sub_82455448', 134, 'sub_82455448+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x82455478;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_824554A0', None, None),
    ('sub_824555B0', 16, 'sub_824555B0+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x824555E0;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_82455608', None, None),
    ('sub_82454EB8', 161, 'sub_82454EB8+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x82454F28;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_82454F5C', None, None),
    ('sub_82455870', 173, 'sub_82455870+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x8245589C;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_824558D0', None, None),
    ('sub_82455708', 183, 'sub_82455708+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x82455734;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_82455768', None, None),
    ('sub_82454450', 27, 'sub_82454450+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x8245447C;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_824544CC', None, None),
    ('sub_824549F0', 6, 'sub_824549F0+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x82454A98;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_82454AF8', None, None),
    ('sub_824539D8', 64, 'sub_824539D8+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x82453A9C;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_82453AFC', None, None),
    ('sub_824548A8', 72, 'sub_824548A8+GET-CHAIN-A', ('\t// bl 0x82453538', '\tctx.lr = 0x824548CC;', '\tsub_82453538(ctx, base);'), 3, 'r3', 'loc_8245491C', None, None),
    ('sub_824C8940', 129, 'sub_824C8940+GET-CHAIN-B', ('\t// bl 0x824139b0', '\tctx.lr = 0x824C89F4;', '\tsub_824139B0(ctx, base);'), 3, 'r3', None, ('loc_824C8940_r30_skip:\n', ('\t// addi r1,r1,128', '\tctx.r1.s64 = ctx.r1.s64 + 128;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r30,-24(r1)', '\tctx.r30.u64 = REX_LOAD_U64(ctx.r1.u32 + -24);', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), None),
    ('sub_824C9A60', 136, 'sub_824C9A60+GET-CHAIN-B', ('\t// bl 0x824139b0', '\tctx.lr = 0x824C9B58;', '\tsub_824139B0(ctx, base);'), 3, 'r3', 'loc_824C9C18', None, '\t// GUARD_R30 sub_824C9A60+GET-CHAIN-B: sub_824139B0 devuelve 0 si su Alloc(16) fallo; sub_82436630 lee [r3+4] -> SIGSEGV en base+4 (crash-(i)); C9A60 devuelve `this` (r30): se replica `mr r3,r30` antes de saltar a loc_824C9C18 (etiqueta de fallo del propio codigo).\n\tif (ctx.r3.u32 == 0) {\n\t\tctx.r3.u64 = ctx.r30.u64;\n\t\tgoto loc_824C9C18;\n\t}\n'),
    ('sub_8247B6D0', 21, 'sub_8247B6D0+59F10-RET', ('\t// bl 0x82459f10', '\tctx.lr = 0x8247B6EC;', '\tsub_82459F10(ctx, base);'), 3, 'r3', None, ('loc_8247B6D0_r30_skip:\n', ('\t// addi r1,r1,96', '\tctx.r1.s64 = ctx.r1.s64 + 96;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), '\t// GUARD_R30 sub_8247B6D0+59F10-RET: sub_82459F10 devuelve 0 si su Alloc(56) fallo; el uso de r3 aguas abajo (r4=r3 -> sub_82474328 lee [r3+52]) leeria [0+52] -> SIGSEGV en base+52 (crash-(i)); 7B6D0 devuelve `this` (r31): se replica `mr r3,r31` antes de saltar al epilogo.\n\tif (ctx.r3.u32 == 0) {\n\t\tctx.r3.u64 = ctx.r31.u64;\n\t\tgoto loc_8247B6D0_r30_skip;\n\t}\n'),
]

R30_IDS = {t[2] for t in TARGETS_R30}


def _r30_comment(tag):
    """Comentario de una linea para el bloque R30 (por familia)."""
    if "+59F10-RET" in tag:
        return ("sub_82459F10 devuelve 0 si su Alloc(56) fallo; "
                "el uso de r3 aguas abajo (r4=r3 -> sub_82474328 "
                "lee [r3+52]) leeria [0+52] -> SIGSEGV en base+52 "
                "(crash-(i))")
    if "+GET-CHAIN-A" in tag:
        return ("sub_82453538 devuelve 0 si su Alloc(8) fallo; "
                "sub_82438A80 lee [r3+0] -> SIGSEGV en base+0 "
                "(crash-(i)); se salta a la etiqueta de camino-nulo "
                "del propio bucle (misma semantica que su chequeo del "
                "singleton)")
    return ("sub_824139B0 devuelve 0 si su Alloc(16) fallo; "
            "sub_82436630 lee [r3+4] -> SIGSEGV en base+4 (crash-(i))")


def _r30_snippet(tag, reg, skip):
    return ("\t// %s %s: %s\n"
            "\tif (ctx.%s.u32 == 0) goto %s;\n"
            % (R30_MARKER, tag, _r30_comment(tag), reg, skip))


# ===========================================================================
# Fase 2j: Ronda 31 (A2) — entry-guards, arg-guards 59F10, ALLOC 12398,
# ENTRY AA9710 (pool TLS), ALLOC-RET 828EC410.
# ===========================================================================
R31_MARKER = "GUARD_R31"
TARGETS_R31 = [
    # --- A2-R31-01: entry-guard C5FA8 (ALTO) ---
    # sub_824C5FA8 valida un puntero llamando a sub_824C5EC8, cuya primera
    # instruccion tras el prologo es `lwz r31,44(r3)` -> [0+44] SIGSEGV si
    # arg 0. Los 10 call-sites chequean el retorno inmediatamente; los 7
    # abiertos de R30 son elementos de array sin chequear. La entry-guard
    # salta a loc_824C5FD8, que hace `li r11,0` -> FDC pone r3=0 y el
    # epilogo retorna 0 ("no valido"). Sin temps construidos antes.
    ('sub_824C5FA8', 185, 'sub_824C5FA8+ENTRY', ('\t// stwu r1,-96(r1)', '\tea = -96 + ctx.r1.u32;', '\tREX_STORE_U32(ea, ctx.r1.u32);', '\tctx.r1.u32 = ea;', '\t// mr r10,r3', '\tctx.r10.u64 = ctx.r3.u64;'), 4, 'r3', 'loc_824C5FD8', None, None),
    # --- A2-R31-02: entry-guard 5DD28 (ALTO) ---
    # sub_8245DD28 llama a 59F10 con `this` directo (r3 de entrada); el
    # ret-guard R24 ya manda 59F10-ret==0 a loc_8245DD68. Devuelve un int
    # (mr r3,r29 en DD90; 7 por defecto o [r11+60]). La entry-guard salta
    # a DD68: clrlwi r11,r30,24 (r30=0 -> r11=0), rama singleton, retorno
    # via DD90 mr r3,r29 (=7); la rama singleton en DD68 no usa `this`.
    ('sub_8245DD28', 21, 'sub_8245DD28+ENTRY', ('\t// li r29,7', '\tctx.r29.s64 = 7;', '\t// li r30,0', '\tctx.r30.s64 = 0;', '\t// bl 0x82459f10', '\tctx.lr = 0x8245DD40;', '\tsub_82459F10(ctx, base);'), 4, 'r3', 'loc_8245DD68', None, None),
    # --- A2-R31-03: entry-guard 67DB0 (ALTO) ---
    # sub_82467DB0 guarda r4 en r25 en la entrada (nunca se reescribe) y lo
    # usa en `mr r3,r25; bl 61508` y `mr r3,r25; bl 59F10`. 61508 lee
    # [r3+8] en su entrada -> [0+8] si r25==0. Sus 3 llamadores pasan r4 =
    # su propio r4 de entrada (PARAM-PASS) y los 3 sitios diferidos de R30
    # (68EA8/69458/691A0) cargan r4 de un campo lazy +136 que puede ser 0.
    # Etiqueta nueva antes del unico epilogo (addi r1,r1,512). La entry-guard
    # NO sustituye los arg-guards de los wrappers (68290/681C0 llaman
    # despues a 59F10 con su propio r3): hacen falta AMBAS.
    ('sub_82467DB0', 51, 'sub_82467DB0+ENTRY', ('\t// stwu r1,-512(r1)', '\tea = -512 + ctx.r1.u32;', '\tREX_STORE_U32(ea, ctx.r1.u32);', '\tctx.r1.u32 = ea;', '\t// lis r10,-32048', '\tctx.r10.s64 = -2100297728;'), 4, 'r4', None, ('loc_82467DB0_r31_skip:\n', ('\t// addi r1,r1,512', '\tctx.r1.s64 = ctx.r1.s64 + 512;', '\t// b 0x82a3653c', '\t__restgprlr_25(ctx, base);', '\treturn;', '}'), 0), None),
    # --- A2-R31-04: arg-guards 59F10 en 13 wrappers (ALTO) ---
    # Los 13 wrappers hacen `mr r3,rX; bl 59F10` con rX = campo lazy
    # (*(r30+136), *(r30+148) o r4 de entrada) que puede ser 0; 59F10 lee
    # [r3+4] en su entrada. La guardia va ANTES del bl (insert_after=0) y
    # salta a la etiqueta del ret-guard R24/R26 que ya cubre cada wrapper
    # (misma cola de fallo: r3==0 al llegar al skip). 9 standard + 1
    # custom-restore (62B88) + 3 customs this-restore (67508/67C10/67938).
    ('sub_82467048', 104, 'sub_82467048+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824670B8;', '\tsub_82459F10(ctx, base);'), 0, 'r30', 'loc_82467198', None, None),
    ('sub_82465098', 129, 'sub_82465098+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824651A8;', '\tsub_82459F10(ctx, base);'), 0, 'r28', 'loc_82465098_r24_skip', None, None),
    ('sub_82466948', 132, 'sub_82466948+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82466990;', '\tsub_82459F10(ctx, base);'), 0, 'r30', 'loc_82466948_r24_skip', None, None),
    ('sub_82467508', 146, 'sub_82467508+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82467584;', '\tsub_82459F10(ctx, base);'), 0, 'r29', 'loc_82467508_r26_skip', None,
     '\t// GUARD_R31 sub_82467508+ARG-59F10: 59F10 recibe `this`==0 (r29==0:\n'
     '\t// el llamador paso un `this` nulo); su primera instruccion `lwz\n'
     '\t// r11,4(r3)` leeria [0+4] -> SIGSEGV en base+4 (crash-(i)). La\n'
     '\t// cola del ret-guard R26 espera r3==`this` (r30, entrada, sin\n'
     '\t// reescritura); se restaura antes de saltar.\n'
     '\tif (ctx.r29.u32 == 0) {\n'
     '\t\tctx.r3.u64 = ctx.r30.u64;\n'
     '\t\tgoto loc_82467508_r26_skip;\n'
     '\t}\n'),
    ('sub_82462A88', 17, 'sub_82462A88+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82462B08;', '\tsub_82459F10(ctx, base);'), 0, 'r28', 'loc_82462B1C', None, None),
    ('sub_82465AD8', 170, 'sub_82465AD8+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82465B10;', '\tsub_82459F10(ctx, base);'), 0, 'r29', 'loc_82465AD8_r24_skip', None, None),
    ('sub_82465EB8', 27, 'sub_82465EB8+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82465FCC;', '\tsub_82459F10(ctx, base);'), 0, 'r28', 'loc_82465EB8_r24_skip', None, None),
    ('sub_82467C10', 40, 'sub_82467C10+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82467C38;', '\tsub_82459F10(ctx, base);'), 0, 'r4', 'loc_82467C10_r26_skip', None,
     '\t// GUARD_R31 sub_82467C10+ARG-59F10: 59F10 recibe `this`==0 (r4==0:\n'
     '\t// el llamador paso un `this` nulo); su primera instruccion `lwz\n'
     '\t// r11,4(r3)` leeria [0+4] -> SIGSEGV en base+4 (crash-(i)). La\n'
     '\t// cola del ret-guard R26 espera r3==`this` (r29, entrada, sin\n'
     '\t// reescritura); se restaura antes de saltar.\n'
     '\tif (ctx.r4.u32 == 0) {\n'
     '\t\tctx.r3.u64 = ctx.r29.u64;\n'
     '\t\tgoto loc_82467C10_r26_skip;\n'
     '\t}\n'),
    ('sub_824681C0', 56, 'sub_824681C0+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824681F4;', '\tsub_82459F10(ctx, base);'), 0, 'r30', 'loc_82468270', None, None),
    ('sub_82468290', 57, 'sub_82468290+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824682BC;', '\tsub_82459F10(ctx, base);'), 0, 'r31', 'loc_82468374', None, None),
    ('sub_82467938', 62, 'sub_82467938+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82467960;', '\tsub_82459F10(ctx, base);'), 0, 'r4', 'loc_82467938_r26_skip', None,
     '\t// GUARD_R31 sub_82467938+ARG-59F10: 59F10 recibe `this`==0 (r4==0:\n'
     '\t// el llamador paso un `this` nulo); su primera instruccion `lwz\n'
     '\t// r11,4(r3)` leeria [0+4] -> SIGSEGV en base+4 (crash-(i)). La\n'
     '\t// cola del ret-guard R26 espera r3==`this` (r30, entrada, sin\n'
     '\t// reescritura); se restaura antes de saltar.\n'
     '\tif (ctx.r4.u32 == 0) {\n'
     '\t\tctx.r3.u64 = ctx.r30.u64;\n'
     '\t\tgoto loc_82467938_r26_skip;\n'
     '\t}\n'),
    ('sub_824667B0', 71, 'sub_824667B0+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x824667E8;', '\tsub_82459F10(ctx, base);'), 0, 'r30', 'loc_82466910', None, None),
    ('sub_82462B88', 72, 'sub_82462B88+ARG-59F10', ('\t// bl 0x82459f10', '\tctx.lr = 0x82462BC0;', '\tsub_82459F10(ctx, base);'), 0, 'r4', 'loc_82462B88_r24_skip', None,
     '\t// GUARD_R31 sub_82462B88+ARG-59F10: 59F10 recibe `this`==0 (r4==0:\n'
     '\t// el llamador paso un `this` nulo); su primera instruccion `lwz\n'
     '\t// r11,4(r3)` leeria [0+4] -> SIGSEGV en base+4 (crash-(i)). La\n'
     '\t// cola del ret-guard R24 espera r31==0 (el `li r31,0` de la region\n'
     '\t// saltada) y r11==-32253 (el `lis r11,-32253` de la region\n'
     '\t// saltada; addi r4,r11,23694 -> 0x82035C8E, string para 12398).\n'
     '\t// [r1+416] ya esta escrito antes de la guardia (stw en 10077).\n'
     '\t// Sin el restore, r31/r11 son basura del llamador.\n'
     '\tif (ctx.r4.u32 == 0) {\n'
     '\t\tctx.r31.s64 = 0;\n'
     '\t\tr11.s64 = -2113732608;\n'
     '\t\tgoto loc_82462B88_r24_skip;\n'
     '\t}\n'),
    # --- A2-R31-05: ALLOC 12398 (MEDIO, familia nueva) ---
    # sub_82412398 (copia de string) hace Alloc(len+5) via C4CB0 y luego
    # `stw r30,0(r11)` -> escribe en [0+0] si Alloc devuelve 0. El custom
    # guarda 0 en [r29+0] (out-ptr, sin reescrituras) y salta al epilogo:
    # reproduce EXACTAMENTE el camino r4==0 que ya existe, luego todos
    # los llamadores lo toleran (el valor 0 ya esta en el dominio de
    # salida de la funcion). Etiqueta nueva antes del epilogo final.
    ('sub_82412398', 128, 'sub_82412398+ALLOC', ('\t// mr r11,r3', '\tr11.u64 = ctx.r3.u64;', '\t// addi r3,r3,4', '\tctx.r3.s64 = ctx.r3.s64 + 4;'), 2, 'r11', None, ('loc_82412398_r31_skip:\n', ('\t// addi r1,r1,112', '\tctx.r1.s64 = ctx.r1.s64 + 112;', '\t// b 0x82a3654c', '\t__restgprlr_29(ctx, base);', '\treturn;', '}'), 0),
     '\t// GUARD_R31 sub_82412398+ALLOC: Alloc(len+5) via C4CB0 devolvio 0;\n'
     '\t// el `stw r30,0(r11)` siguiente escribiria en [0+0] -> SIGSEGV.\n'
     '\t// Se guarda 0 en [r29+0] (out-ptr, el mismo valor que el camino\n'
     '\t// r4==0 ya existente) y se salta al epilogo.\n'
     '\tif (r11.u32 == 0) {\n'
     '\t\tREX_STORE_U32(ctx.r29.u32 + 0, r11.u32);\n'
     '\t\tgoto loc_82412398_r31_skip;\n'
     '\t}\n'),
    # --- A2-R31-06: entry-guard AA9710 (ALTO) ---
    # sub_82AA9710 (allocador de pool TLS) lee [r3+8]/[r3+16] en la entrada.
    # 63 llamadores totales en el arbol; 27 alimentados por SIB. La
    # entry-guard salta a loc_82AA97CC (epilogo compartido): en el camino
    # de fallo del Alloc interno r3=0 ya ahi, y en el camino de la
    # entry-guard r3=0 (el arg) -> devuelve 0, el valor de fallo existente
    # que los llamadores ya manejan (p. ej. 82AAA9C0 chequea r3==0).
    ('sub_82AA9710', 159, 'sub_82AA9710+ENTRY', ('\t// stwu r1,-128(r1)', '\tea = -128 + ctx.r1.u32;', '\tREX_STORE_U32(ea, ctx.r1.u32);', '\tctx.r1.u32 = ea;', '\t// lwz r10,8(r3)', '\tctx.r10.u64 = REX_LOAD_U32(ctx.r3.u32 + 8);'), 4, 'r3', 'loc_82AA97CC', None, None),
    # --- A2-R31-07: guardia ALLOC-RET 828EC410 (ALTO) ---
    # sub_828EC410 (Alloc virtual 32,16) chequea el retorno de Alloc y pone
    # r30=0 si falla, pero luego hace incondicionalmente `lwz r3,0(r30)` ->
    # [0+0] SIGSEGV si Alloc falla. La funcion DEVUELVE r30 (mr r3,r30 en
    # 828EC4E8); 0 es el valor de fallo disenado. La guardia salta a 4E8
    # (mr r3,r30 + epilogo) -> retorna 0. Sin temps construidos antes del
    # punto de guardia (r28/r29/r31 son saved regs propios de la funcion).
    ('sub_828EC410', 106, 'sub_828EC410+ALLOC-RET', ('loc_828EC474:', '\t// rlwinm r28,r28,4,0,27', '\tctx.r28.u64 = __builtin_rotateleft64(ctx.r28.u32 | (ctx.r28.u64 << 32), 4) & 0xFFFFFFF0;'), 1, 'r30', 'loc_828EC4E8', None, None),
]
R31_IDS = {t[2] for t in TARGETS_R31}


def _r31_comment(tag, check_reg=None, skip_label=None):
    if tag == 'sub_824C5FA8+ENTRY':
        return ("// GUARD_R31 sub_824C5FA8+ENTRY: C5EC8 lee [r3+44] en su entrada "
                "(primera instruccion tras el prologo) -> [0+44] SIGSEGV si el "
                "arg es 0. Los 7 call-sites abiertos de R30 son elementos de "
                "array sin chequear; el skip FD8 pone r3=0 (camino de fallo "
                "propio de la funcion).")
    if tag == 'sub_8245DD28+ENTRY':
        return ("// GUARD_R31 sub_8245DD28+ENTRY: 59F10 recibe `this`==0; su "
                "primera instruccion `lwz r11,4(r3)` leeria [0+4] -> SIGSEGV "
                "en base+4. El skip DD68 no usa `this` y retorna 7 (valor por "
                "defecto, mr r3,r29 en DD90).")
    if tag == 'sub_82467DB0+ENTRY':
        return ("// GUARD_R31 sub_82467DB0+ENTRY: r4==0 (campo lazy +136 del "
                "llamador, puede ser 0); 61508 lee [r3+8] en su entrada -> "
                "[0+8] SIGSEGV. La funcion es void; la etiqueta nueva salta "
                "al epilogo (addi r1,r1,512).")
    if '+ARG-59F10' in tag:
        return ("// GUARD_R31 " + tag + ": 59F10 recibe `this`==0 (campo lazy "
                "o r4 de entrada nulo); su primera instruccion `lwz r11,4(r3)` "
                "leeria [0+4] -> SIGSEGV en base+4 (crash-(i)). Se salta a la "
                "etiqueta del ret-guard que ya cubre este wrapper (misma "
                "cola de fallo: r3==0 al llegar al skip).")
    if tag == 'sub_82AA9710+ENTRY':
        return ("// GUARD_R31 sub_82AA9710+ENTRY: el allocador de pool lee "
                "[r3+8]/[r3+16] en su entrada -> [0+8] SIGSEGV si el pool TLS "
                "es 0. El skip 97CC es el epilogo compartido, donde r3=0 ya "
                "es el valor de fallo del Alloc interno.")
    if tag == 'sub_828EC410+ALLOC-RET':
        return ("// GUARD_R31 sub_828EC410+ALLOC-RET: Alloc virtual (32,16) "
                "devolvio 0 (r30=0) y el `lwz r3,0(r30)` siguiente leeria "
                "[0+0] -> SIGSEGV. La funcion devuelve r30 (mr r3,r30 en "
                "4E8); 0 es el valor de fallo disenado.")
    return "// GUARD_R31 " + tag + ": r3==0."


def _r31_snippet(tag, check_reg=None, skip_label=None):
    return _r31_comment(tag, check_reg, skip_label) + "\n\tif (ctx." + check_reg + ".u32 == 0) goto " + skip_label + ";\n"


# ===========================================================================
# Fase 2k: Ronda 32 (A2) — TLS-DEREF (37), C54D0, 669C90/6AE1D8, entry-guards
# SIB (C1ABC8, 1DD860, F29F0, A32150, B24440, A3B230).
# ===========================================================================
R32_MARKER = "GUARD_R32"
TARGETS_R32 = [
    # --- TLS-DEREF (37): AAD660 (wrapper de KeTlsGetValue) devuelve 0 si el
    # indice TLS global es -1 o el slot no esta fijado para el hilo; la
    # carga siguiente ([r3+N]) leeria [0+N] -> SIGSEGV antes de la llamada.
    # La guardia va ANTES de la carga (insert_after=0) y salta a la
    # etiqueta de fallo que ya cubre el retorno-0 del allocador (misma
    # cola de fallo: r3==0 al llegar al skip). CANON-E salta a una
    # etiqueta nueva antes del epilogo; los 4 CUSTOM replican el stw del
    # camino de fallo con r3==0 antes de saltar al bloque E_OUTOFMEMORY.
    ('sub_82AAA9C0', 0, 'sub_82AAA9C0+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAAA34', None, None),
    ('sub_82AACBB0', 108, 'sub_82AACBB0+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AACC34', None, None),
    ('sub_82AAB7E0', 109, 'sub_82AAB7E0+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAB87C', None, None),
    ('sub_82ADCA60', 109, 'sub_82ADCA60+TLS', ('\t// lwz r3,12(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 12);'), 0, 'r3', 'loc_82ADCAA4', None, None),
    ('sub_82AAD498', 111, 'sub_82AAD498+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAD4FC', None, None),
    ('sub_82AAD118', 118, 'sub_82AAD118+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAD188', None, None),
    ('sub_82AA97D8', 122, 'sub_82AA97D8+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', None, ('loc_82AA97D8_r32_skip:\n', ('\t// addi r1,r1,96', '\tctx.r1.s64 = ctx.r1.s64 + 96;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), None),
    ('sub_82AAB3B8', 128, 'sub_82AAB3B8+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAB430', None, None),
    ('sub_82AAAF90', 13, 'sub_82AAAF90+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAAFFC', None, None),
    ('sub_82AAB1A0', 132, 'sub_82AAB1A0+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAB204', None, None),
    ('sub_82ADD1F0', 132, 'sub_82ADD1F0+TLS', ('\t// lwz r3,4(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 4);'), 0, 'r3', 'loc_82ADD234', None, None),
    ('sub_82ADD248', 14, 'sub_82ADD248+TLS', ('\t// lwz r11,4(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 4);'), 0, 'r3', 'loc_82ADD274', None, None),
    ('sub_82AA9900', 141, 'sub_82AA9900+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AA9954', None, None),
    ('sub_82ADCE18', 148, 'sub_82ADCE18+TLS#1', ('\t// lwz r3,16(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 16);', '\t// bl 0x82aa9710', '\tctx.lr = 0x82ADCEB8;'), 0, 'r3', 'loc_82ADCEC4', None, '\t// GUARD_R32 sub_82ADCE18+TLS#1: AAD660 devolvio 0 (slot TLS sin fijar);\n\t// el deref [r3+16] leeria [0+16] -> SIGSEGV. el stw r3,8(r31) del camino normal (AA9710-ret==0) se salta; sin\n\t// el store, [r31+8] quedaria stale y ADCEF0 lo usaria como dst de\n\t// A36F80 (memcpy). Se replica el store con r3==0 y se salta al\n\t// bloque E_OUTOFMEMORY (ADCEC4), el mismo del camino de fallo.\n\tif (ctx.r3.u32 == 0) {\n\t\tREX_STORE_U32(ctx.r31.u32 + 8, ctx.r3.u32);\n\t\tgoto loc_82ADCEC4;\n\t}\n'),
    ('sub_82ADCE18', 148, 'sub_82ADCE18+TLS#2', ('\t// lwz r3,16(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 16);', '\t// bl 0x82aa9710', '\tctx.lr = 0x82ADCEE4;'), 0, 'r3', 'loc_82ADCEC4', None, '\t// GUARD_R32 sub_82ADCE18+TLS#2: AAD660 devolvio 0 (slot TLS sin fijar);\n\t// el deref [r3+16] leeria [0+16] -> SIGSEGV. el stw r3,16(r31) del camino normal (AA9710-ret==0) se salta; sin\n\t// el store, [r31+16] quedaria stale. Se replica el store con r3==0\n\t// y se salta al bloque E_OUTOFMEMORY (ADCEC4).\n\tif (ctx.r3.u32 == 0) {\n\t\tREX_STORE_U32(ctx.r31.u32 + 16, ctx.r3.u32);\n\t\tgoto loc_82ADCEC4;\n\t}\n'),
    ('sub_82AABDA0', 149, 'sub_82AABDA0+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AABE48', None, None),
    ('sub_82AA9858', 152, 'sub_82AA9858+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', None, ('loc_82AA9858_r32_skip:\n', ('\t// addi r1,r1,96', '\tctx.r1.s64 = ctx.r1.s64 + 96;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), None),
    ('sub_82AAAD88', 152, 'sub_82AAAD88+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAADE8', None, None),
    ('sub_82ADC9E8', 154, 'sub_82ADC9E8+TLS', ('\t// stw r31,16(r3)', '\tREX_STORE_U32(ctx.r3.u32 + 16, ctx.r31.u32);'), 0, 'r3', None, ('loc_82ADC9E8_r32_skip:\n', ('\t// addi r1,r1,96', '\tctx.r1.s64 = ctx.r1.s64 + 96;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), None),
    ('sub_82AAC2A8', 157, 'sub_82AAC2A8+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAC328', None, None),
    ('sub_82AAA100', 169, 'sub_82AAA100+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAA178', None, None),
    ('sub_82ADCA20', 172, 'sub_82ADCA20+TLS', ('\t// lwz r3,16(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 16);'), 0, 'r3', None, ('loc_82ADCA20_r32_skip:\n', ('\t// addi r1,r1,96', '\tctx.r1.s64 = ctx.r1.s64 + 96;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), None),
    ('sub_82AAA6C0', 173, 'sub_82AAA6C0+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAA744', None, None),
    ('sub_82ADCAF8', 18, 'sub_82ADCAF8+TLS#1', ('\t// lwz r3,16(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 16);', '\t// bl 0x82aa9710', '\tctx.lr = 0x82ADCD94;'), 0, 'r3', 'loc_82ADCDA0', None, '\t// GUARD_R32 sub_82ADCAF8+TLS#1: AAD660 devolvio 0 (slot TLS sin fijar);\n\t// el deref [r3+16] leeria [0+16] -> SIGSEGV. el stw r3,8(r30) del camino normal (AA9710-ret==0) se salta; sin\n\t// el store, [r30+8] quedaria stale y ADCDCC lo lee como arg de\n\t// A38A70. Se replica el store con r3==0 y se salta al bloque\n\t// E_OUTOFMEMORY (ADCDA0), el mismo del camino de fallo.\n\tif (ctx.r3.u32 == 0) {\n\t\tREX_STORE_U32(ctx.r30.u32 + 8, ctx.r3.u32);\n\t\tgoto loc_82ADCDA0;\n\t}\n'),
    ('sub_82ADCAF8', 18, 'sub_82ADCAF8+TLS#2', ('\t// lwz r3,16(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 16);', '\t// bl 0x82aa9710', '\tctx.lr = 0x82ADCDC0;'), 0, 'r3', 'loc_82ADCDA0', None, '\t// GUARD_R32 sub_82ADCAF8+TLS#2: AAD660 devolvio 0 (slot TLS sin fijar);\n\t// el deref [r3+16] leeria [0+16] -> SIGSEGV. el stw r3,16(r30) del camino normal (AA9710-ret==0) se salta; sin\n\t// el store, [r30+16] quedaria stale. Se replica el store con r3==0\n\t// y se salta al bloque E_OUTOFMEMORY (ADCDA0).\n\tif (ctx.r3.u32 == 0) {\n\t\tREX_STORE_U32(ctx.r30.u32 + 16, ctx.r3.u32);\n\t\tgoto loc_82ADCDA0;\n\t}\n'),
    ('sub_82AAD590', 181, 'sub_82AAD590+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAD5F4', None, None),
    ('sub_82AA9F10', 183, 'sub_82AA9F10+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AA9F64', None, None),
    ('sub_82AA9B30', 190, 'sub_82AA9B30+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AA9BA4', None, None),
    ('sub_82AACD08', 22, 'sub_82AACD08+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AACD70', None, None),
    ('sub_82AAABF8', 24, 'sub_82AAABF8+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAAC5C', None, None),
    ('sub_82ADD1B8', 26, 'sub_82ADD1B8+TLS', ('\t// stw r31,8(r3)', '\tREX_STORE_U32(ctx.r3.u32 + 8, ctx.r31.u32);'), 0, 'r3', None, ('loc_82ADD1B8_r32_skip:\n', ('\t// addi r1,r1,96', '\tctx.r1.s64 = ctx.r1.s64 + 96;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), None),
    ('sub_82AAD378', 45, 'sub_82AAD378+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAD3E0', None, None),
    ('sub_82AAC780', 64, 'sub_82AAC780+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAC814', None, None),
    ('sub_82ADCAB8', 65, 'sub_82ADCAB8+TLS', ('\t// lwz r11,12(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 12);'), 0, 'r3', 'loc_82ADCAE4', None, None),
    ('sub_82AACEF0', 8, 'sub_82AACEF0+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AACF4C', None, None),
    ('sub_82AA9810', 80, 'sub_82AA9810+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', None, ('loc_82AA9810_r32_skip:\n', ('\t// addi r1,r1,112', '\tctx.r1.s64 = ctx.r1.s64 + 112;', '\t// lwz r12,-8(r1)', '\tr12.u64 = REX_LOAD_U32(ctx.r1.u32 + -8);', '\t// mtlr r12', '\tctx.lr = r12.u64;', '\t// ld r30,-24(r1)', '\tctx.r30.u64 = REX_LOAD_U64(ctx.r1.u32 + -24);', '\t// ld r31,-16(r1)', '\tctx.r31.u64 = REX_LOAD_U64(ctx.r1.u32 + -16);', '\t// blr ', '\treturn;', '}'), 0), None),
    ('sub_82AAA360', 92, 'sub_82AAA360+TLS', ('\t// lwz r3,0(r3)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82AAA3D0', None, None),
    # --- A2-R32-C54D0: arg-guard 5DDA0 (ALTO) ---
    # sub_824C54D0 carga [r6+156] (elemento del array del manager global
    # 0x82CEB1C8) y llama a 5DDA0, que lee [r3+52] en su entrada. La
    # procedencia del array NO se cerro (el global se usa en 1026 sitios;
    # los stores a +156 son ubicuos, incl. una llamada vtable en 5D2EF0):
    # la guarda es segura porque almacenar 0 es EXACTAMENTE el valor de
    # fallo ya probado de 5DDA0 (Alloc fallido -> li r3,0, stw [r31+52]).
    ('sub_824C54D0', 91, 'sub_824C54D0+ARG-5DDA0', ('\t// lwz r3,156(r6)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r6.u32 + 156);', '\t// bl 0x8245dda0', '\tctx.lr = 0x824C5508;', '\tsub_8245DDA0(ctx, base);'), 2, 'r3', None, ('loc_824C54D0_r32_skip:\n', ('\t// stw r3,156(r31)', '\tREX_STORE_U32(ctx.r31.u32 + 156, ctx.r3.u32);', '\t// addi r1,r1,96', '\tctx.r1.s64 = ctx.r1.s64 + 96;'), 0), None),
    # --- A2-R32-669C90: entry-guard + load-guard 6AE1D8 (ALTO) ---
    # sub_82669C90 lee [r3+80] en su entrada; su unico llamador externo
    # (6AE1D8) le pasa r3==0 cuando [this+140]==0, y su llamada recursiva
    # pasa elementos del array [r28+376]. Devuelve int (r27: 1/0) y ya
    # retorna 0 en loc_82669D54 (fallo recursivo). La load-guard cubre el
    # caso [r3+136]==0 con [r3+140]!=0 (la carga misma crashearia).
    ('sub_82669C90', 17, 'sub_82669C90+ENTRY', ('\t// stwu r1,-128(r1)', '\tea = -128 + ctx.r1.u32;', '\tREX_STORE_U32(ea, ctx.r1.u32);', '\tctx.r1.u32 = ea;', '\t// lwz r8,80(r3)', '\tctx.r8.u64 = REX_LOAD_U32(ctx.r3.u32 + 80);'), 4, 'r3', 'loc_82669D54', None, None),
    ('sub_826AE1D8', 0, 'sub_826AE1D8+LOAD-136', ('\t// lwz r11,136(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 136);', '\t// lwz r3,0(r11)', '\tctx.r3.u64 = REX_LOAD_U32(r11.u32 + 0);'), 2, 'r11', 'loc_826AE208', None, '\t// GUARD_R32 sub_826AE1D8+LOAD-136: el buffer lazy [r3+136] es 0\n\t// ([r3+140]==0 lo salta, pero [r3+136]==0 con [r3+140]!=0 llega\n\t// aqui); el `lwz r3,0(r11)` leeria [0+0] -> SIGSEGV. Se salta a\n\t// loc_826AE208 (li r3,0), el mismo camino que toma [r3+140]==0;\n\t// la entry-guard de 669C90 convierte ese r3==0 en retorno 0.\n\tif (r11.u32 == 0) goto loc_826AE208;\n'),
    # --- Entry-guards SIB (6): el callee desreferencia r3 en su entrada y
    # el valor de fallo ya existe en su dominio de retorno; todos los
    # llamadores lo toleran (ver evidence-a2.md S3: retuse completo).
    # C1ABC8: lista enlazada, retorna 1 (not-found); 1DD860: busqueda,
    # retorna 0 (not-found); F29F0: test de bit, retorna 0 (hoja);
    # A32150/B24440: append a buffer, void; A3B230: strchr, retorna 0.
    ('sub_82C1ABC8', 171, 'sub_82C1ABC8+ENTRY', ('\t// lwz r8,16(r3)', '\tctx.r8.u64 = REX_LOAD_U32(ctx.r3.u32 + 16);'), 0, 'r3', 'loc_82C1AC28', None, None),
    ('sub_821DD860', 193, 'sub_821DD860+ENTRY', ('\t// stwu r1,-128(r1)', '\tea = -128 + ctx.r1.u32;', '\tREX_STORE_U32(ea, ctx.r1.u32);', '\tctx.r1.u32 = ea;', '\t// lwz r11,452(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 452);'), 4, 'r3', 'loc_821DD8D0', None, None),
    ('sub_824F29F0', 133, 'sub_824F29F0+ENTRY', ('\t// lis r11,-32177', '\tr11.s64 = -2108751872;', '\t// lwz r10,8(r3)', '\tctx.r10.u64 = REX_LOAD_U32(ctx.r3.u32 + 8);'), 2, 'r3', None, ('loc_824F29F0_r32_skip:\n', ('\treturn;', '}'), 0), None),
    ('sub_82A32150', 119, 'sub_82A32150+ENTRY', ('\t// stwu r1,-112(r1)', '\tea = -112 + ctx.r1.u32;', '\tREX_STORE_U32(ea, ctx.r1.u32);', '\tctx.r1.u32 = ea;', '\t// lwz r11,28(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 28);'), 4, 'r3', 'loc_82A321F4', None, None),
    ('sub_82B24440', 67, 'sub_82B24440+ENTRY', ('\t// stwu r1,-112(r1)', '\tea = -112 + ctx.r1.u32;', '\tREX_STORE_U32(ea, ctx.r1.u32);', '\tctx.r1.u32 = ea;', '\t// lwz r11,28(r3)', '\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 28);'), 4, 'r3', 'loc_82B244E4', None, None),
    ('sub_82A3B230', 171, 'sub_82A3B230+ENTRY', ('\t// lbz r6,0(r3)', '\tctx.r6.u64 = REX_LOAD_U8(ctx.r3.u32 + 0);'), 0, 'r3', 'loc_82A3B268', None, None),
]
R32_IDS = {t[2] for t in TARGETS_R32}


def _r32_comment(tag, check_reg=None, skip_label=None):
    if '+TLS' in tag:
        return ("// GUARD_R32 " + tag + ": AAD660 (KeTlsGetValue) devolvio 0 "
                "(slot TLS sin fijar); la carga [r3+N] siguiente leeria "
                "[0+N] -> SIGSEGV antes de la llamada. Se salta a la "
                "etiqueta de fallo del allocador (misma cola: r3==0).")
    if tag == 'sub_824C54D0+ARG-5DDA0':
        return ("// GUARD_R32 sub_824C54D0+ARG-5DDA0: [r6+156]==0 (elemento "
                "del array del manager); 5DDA0 lee [r3+52] en su entrada "
                "-> [0+52] SIGSEGV. Se salta al stw con r3==0: almacenar 0 "
                "es el valor de fallo ya probado de 5DDA0 (Alloc fallido).")
    if tag == 'sub_82669C90+ENTRY':
        return ("// GUARD_R32 sub_82669C90+ENTRY: 6AE1D8 pasa r3==0 cuando "
                "[this+140]==0; 669C90 lee [r3+80] en su entrada -> [0+80] "
                "SIGSEGV. El skip D54 retorna 0 (valor de fallo existente).")
    if tag == 'sub_82C1ABC8+ENTRY':
        return ("// GUARD_R32 sub_82C1ABC8+ENTRY: la lista es nula (r3==0); "
                "el `lwz r8,16(r3)` leeria [0+16] -> SIGSEGV. El skip "
                "AC28 retorna 1 (not-found); los 20 llamadores ignoran r3.")
    if tag == 'sub_821DD860+ENTRY':
        return ("// GUARD_R32 sub_821DD860+ENTRY: el objeto es nulo (r3==0); "
                "el `lwz r11,452(r3)` leeria [0+452] -> SIGSEGV. El skip "
                "D8D0 retorna 0 (not-found, valor de fallo existente).")
    if tag == 'sub_824F29F0+ENTRY':
        return ("// GUARD_R32 sub_824F29F0+ENTRY: el objeto es nulo (r3==0); "
                "el `lwz r10,8(r3)` leeria [0+8] -> SIGSEGV. La etiqueta "
                "nueva retorna 0 (los 17 llamadores comparan r3 con 0).")
    if tag in ('sub_82A32150+ENTRY', 'sub_82B24440+ENTRY'):
        return ("// GUARD_R32 " + tag + ": el destino del append es nulo "
                "(r3==0); el `lwz r11,28(r3)` leeria [0+28] -> SIGSEGV. "
                "La funcion es void; el epilogo ya existe como skip.")
    if tag == 'sub_82A3B230+ENTRY':
        return ("// GUARD_R32 sub_82A3B230+ENTRY: la cadena es nula (r3==0); "
                "el `lbz r6,0(r3)` leeria [0+0] -> SIGSEGV. El skip B268 "
                "retorna 0 (not-found; los 18 llamadores comparan r3).")
    return "// GUARD_R32 " + tag + ": r3==0."


def _r32_snippet(tag, check_reg=None, skip_label=None):
    return _r32_comment(tag, check_reg, skip_label) + "\n\tif (ctx." + check_reg + ".u32 == 0) goto " + skip_label + ";\n"


# --- RONDA 38: arreglo capa 1 + observacion G1 (veredicto R36) ---
# 1 target de arreglo (GATE-A: salto directo a la puerta C del ctor
# sub_8242EAC8, sin fingir r3 != 0) + 5 de observacion G1 (logs
# REXLOG_INFO, solo cuando cambia, con el mismo mecanismo spdlog que
# R36). REGLA SISTEMICA (informe 10.3): toda guardia nueva loguea la
# primera vez que se dispara; estos targets la cumplen (T1: static bool
# de primera vez; G1: prev con centinela 0xFFFFFFFF, la primera llamada
# siempre loguea). Ningun target quita guardias existentes.
R38_MARKER = "GUARD_R38"
TARGETS_R38 = [
    # --- GATE-A (arreglo capa 1): el global 0x82D17754 (puerta A del ctor
    # sub_8242EAC8) nunca lo escribe el juego: vale 0 siempre y el ctor
    # retornaba con holder 0 (crash R23-1 al pulsar JUGAR). La insercion
    # va tras el compare (insert_after=4) y salta directo al bloque
    # Alloc(20) (puerta C, etiqueta nueva antes del `li r11,1`): el holder
    # se crea con Alloc(20) + sub_82412398 + sub_8241AD10. El registro en
    # lista (puertas A/B) se omite porque el objeto lista no existe.
    # NO se finge r3 != 0: r3 alimenta sub_8242DE20 como `this` (lee
    # [r3+68], cabeza de lista) y un r3 falso leeria/escribiria la pagina
    # cero del guest; sub_82426CF8(0) llamaria a sub_8248D718 con cabeza
    # de lista nula. El `stw r30,80(r1)` saltado se re-ejecuta en la
    # puerta C antes de su uso. El goto es legal: la region saltada no
    # declara variables que se usen despues (solo ctx.rX y llamadas).
    ('sub_8242EAC8', 20, 'sub_8242EAC8+GATE-A', ('\t// lwz r3,30548(r11)', '\tctx.r3.u64 = REX_LOAD_U32(r11.u32 + 30548);', '\t// cmplwi cr6,r3,0', '\tcr6.compare<uint32_t>(ctx.r3.u32, 0, ctx.xer);'), 4, 'r3', 'loc_8242EAC8_r38_gateC', ('loc_8242EAC8_r38_gateC:\n', ('\t// li r11,1', '\tr11.s64 = 1;', '\t// lis r6,16576', '\tctx.r6.s64 = 1086324736;'), 0), '\t// GUARD_R38 sub_8242EAC8+GATE-A: el global 0x82D17754 (puerta A del ctor) nunca lo escribe el juego: vale 0 siempre y el ctor retornaba con holder 0 (crash R23-1 al pulsar JUGAR). No se finge r3!=0: r3 alimenta sub_8242DE20 como `this` ([r3+68] es la cabeza de lista) y un r3 falso leeria/escribiria la pagina cero del guest. Se salta directo al bloque Alloc(20) (puerta C): el holder se crea con Alloc(20) + sub_82412398 + sub_8241AD10; el registro en lista (puertas A/B) se omite porque el objeto lista no existe. Log de primera vez (regla R38 10.3).\n\t{\n\t\tstatic bool r38_gateA_logged = false;\n\t\tif (!r38_gateA_logged) { r38_gateA_logged = true; REXLOG_INFO("G1 GATE-A: sub_8242EAC8 gate A bypassed (global 0x82D17754==0), creating holder"); }\n\t}\n\tgoto loc_8242EAC8_r38_gateC;\n'),
    # --- G1 (observacion capa 2, sub_824C4D70): estado del contenedor al
    # entrar: [container+156] (sub-objeto del ctor) y el campo de
    # sub-estado [[container+160]+4]+12 (1 = retorna sin SetState, 2 =
    # avanza). [container+164] es [r31+4] (r31 = container+160); si es 0
    # el campo se reporta como 0xFFFFFFFF sin leer [0+12].
    ('sub_824C4D70', 32, 'sub_824C4D70+G1-ENTRY', ('\t// addi r31,r3,160', '\tctx.r31.s64 = ctx.r3.s64 + 160;', '\t// mr r30,r3', '\tctx.r30.u64 = ctx.r3.u64;'), 4, 'r3', 'loc_824C4DF0', None, '\t// GUARD_R38 sub_824C4D70+G1-ENTRY: estado del contenedor al entrar (solo cuando cambia). [container+156] es el sub-objeto del ctor; [[container+160]+4]+12 es el campo de sub-estado (1 = retorna sin SetState, 2 = avanza). Log de primera vez / cambio (regla R38 10.3).\n\t{\n\t\tstatic uint32_t g1_prev_c156 = 0xFFFFFFFFu;\n\t\tstatic uint32_t g1_prev_sub = 0xFFFFFFFFu;\n\t\tuint32_t g1_c156 = REX_LOAD_U32(ctx.r30.u32 + 156);\n\t\tuint32_t g1_p = REX_LOAD_U32(ctx.r30.u32 + 164);\n\t\tuint32_t g1_sub = (g1_p != 0) ? REX_LOAD_U32(g1_p + 12) : 0xFFFFFFFFu;\n\t\tif (g1_c156 != g1_prev_c156 || g1_sub != g1_prev_sub) { g1_prev_c156 = g1_c156; g1_prev_sub = g1_sub; REXLOG_INFO("G1 4D70: c156=0x{:x} sub={}", g1_c156, g1_sub); }\n\t}\n'),
    # --- G1: retorno del primer 59F10 (lazy) y [lazy+48] (0 = recurso sin
    # ligar, puerta (d) cerrada). Tras la guardia R24, r3 != 0, asi que
    # [r3+48] es seguro (13AD8 lo lee justo despues).
    ('sub_824C4D70', 32, 'sub_824C4D70+G1-59F10A', ('\t// GUARD_R24 sub_824C4D70+59F10: sub_82459F10 devuelve 0 si su Alloc(56) fallo (crash (iii)); el deref +48 o el callee mediado leeria [0+48] -> SIGSEGV', '\tif (ctx.r3.u32 == 0) goto loc_824C4DF0;'), 2, 'r3', 'loc_824C4DF0', None, '\t// GUARD_R38 sub_824C4D70+G1-59F10A: retorno del primer 59F10 (lazy) y [lazy+48] (0 = recurso sin ligar, puerta (d) cerrada). Solo cuando cambia (regla R38 10.3).\n\t{\n\t\tstatic uint32_t g1_prev_lazy = 0xFFFFFFFFu;\n\t\tstatic uint32_t g1_prev_l48 = 0xFFFFFFFFu;\n\t\tuint32_t g1_l48 = REX_LOAD_U32(ctx.r3.u32 + 48);\n\t\tif (ctx.r3.u32 != g1_prev_lazy || g1_l48 != g1_prev_l48) { g1_prev_lazy = ctx.r3.u32; g1_prev_l48 = g1_l48; REXLOG_INFO("G1 4D70: 59F10#1 ret=0x{:x} lazy48=0x{:x}", ctx.r3.u32, g1_l48); }\n\t}\n'),
    # --- G1: retorno de 13AD8 (1 = nombre ligado, 0 = puerta (d)
    # cerrada). Tras el beq a DF0, r3 != 0.
    ('sub_824C4D70', 32, 'sub_824C4D70+G1-13AD8', ('\t// bl 0x82413ad8', '\tctx.lr = 0x824C4DC4;', '\tsub_82413AD8(ctx, base);'), 9, 'r3', 'loc_824C4DF0', None, '\t// GUARD_R38 sub_824C4D70+G1-13AD8: retorno de 13AD8 (1 = nombre ligado, 0 = puerta (d) cerrada). Solo cuando cambia (regla R38 10.3).\n\t{\n\t\tstatic uint32_t g1_prev_13ad8 = 0xFFFFFFFFu;\n\t\tif (ctx.r3.u32 != g1_prev_13ad8) { g1_prev_13ad8 = ctx.r3.u32; REXLOG_INFO("G1 4D70: 13AD8 ret={}", ctx.r3.u32); }\n\t}\n'),
    # --- G1: retorno del segundo 59F10 (lazy). Tras la guardia R26,
    # r3 != 0.
    ('sub_824C4D70', 32, 'sub_824C4D70+G1-59F10B', ('\t// GUARD_R26 sub_824C4D70+59F10B: 59F10 devuelve 0 si su Alloc falla; el uso de r3 aguas abajo (deref directo o pass-through a 0DBA0/34AE0/34B68/74328) leeria [0+N] -> SIGSEGV (crash-(iii) NO-CHECK)', '\tif (ctx.r3.u32 == 0) goto loc_824C4DF0;'), 2, 'r3', 'loc_824C4DF0', None, '\t// GUARD_R38 sub_824C4D70+G1-59F10B: retorno del segundo 59F10 (lazy). Solo cuando cambia (regla R38 10.3).\n\t{\n\t\tstatic uint32_t g1_prev_59f10b = 0xFFFFFFFFu;\n\t\tif (ctx.r3.u32 != g1_prev_59f10b) { g1_prev_59f10b = ctx.r3.u32; REXLOG_INFO("G1 4D70: 59F10#2 ret=0x{:x}", ctx.r3.u32); }\n\t}\n'),
    # --- G1 (sub_82459F10, salida): retorno ([this+4], el lazy) y holder
    # ([this+0]). La insercion va tras el `lwz r3,4(r31)` de la etiqueta
    # de salida, que tambien es el destino de los saltos internos: el log
    # corre en TODA salida por esa etiqueta. r31 es `this` en toda la
    # funcion; el snippet solo lee ctx.r3/ctx.r31, no los toca.
    ('sub_82459F10', 63, 'sub_82459F10+G1-EXIT', ('loc_82459F98:', '\t// lwz r3,4(r31)', '\tctx.r3.u64 = REX_LOAD_U32(ctx.r31.u32 + 4);'), 3, 'r3', 'loc_82459F98', None, '\t// GUARD_R38 sub_82459F10+G1-EXIT: retorno ([this+4], el lazy) y holder ([this+0]) a la salida. Solo cuando cambia (regla R38 10.3).\n\t{\n\t\tstatic uint32_t g1_prev_ret = 0xFFFFFFFFu;\n\t\tstatic uint32_t g1_prev_holder = 0xFFFFFFFFu;\n\t\tuint32_t g1_holder = REX_LOAD_U32(ctx.r31.u32 + 0);\n\t\tif (ctx.r3.u32 != g1_prev_ret || g1_holder != g1_prev_holder) { g1_prev_ret = ctx.r3.u32; g1_prev_holder = g1_holder; REXLOG_INFO("G1 59F10: ret=0x{:x} holder=0x{:x}", ctx.r3.u32, g1_holder); }\n\t}\n'),
]
R38_IDS = {t[2] for t in TARGETS_R38}


def _r38_comment(tag, check_reg=None, skip_label=None):
    return "// GUARD_R38 " + tag + ": log de primera vez / cambio (regla R38 10.3)."


def _r38_snippet(tag, check_reg=None, skip_label=None):
    return _r38_comment(tag, check_reg, skip_label) + "\n\tif (ctx." + check_reg + ".u32 == 0) goto " + skip_label + ";\n"


def _migrate_711b0(path, lines):
    """Migracion R21 -> R22 de sub_824711B0+168 (SKIP-ONLY -> RECOVER).

    Solo actua si el fichero lleva la guardia MT y define la funcion.
    Deriva los bloques viejo (SKIP) y nuevo (RECOVER) de las plantillas,
    sin texto hardcodeado: si esta el viejo y falta el nuevo, lo reemplaza;
    si esta el nuevo y falta el viejo, no hace nada; cualquier otro estado
    es corrupto y devuelve error (fail-closed, cero ficheros modificados).
    Devuelve (changed, error)."""
    if "DEFINE_REX_FUNC(sub_824711B0)" not in "\n".join(lines):
        return (False, None)
    mt = [t for t in TARGETS_MT if t[0] == "sub_824711B0"][0]
    tag = _mt_tag(mt)
    old = _MT_GUARD_A_SKIP % {"marker": MT_MARKER, "tag": tag, "off": mt[2],
                              "skip": mt[10]}
    new = mt_guard_a(mt)
    old_lines = old.rstrip("\n").split("\n")
    new_lines = new.rstrip("\n").split("\n")
    old_hits = _find_block(lines, old_lines)
    new_hits = _find_block(lines, new_lines)
    if new_hits and not old_hits:
        return (False, None)  # ya migrado
    if old_hits and not new_hits:
        if len(old_hits) != 1:
            return (False,
                    f"{path}: sub_824711B0: bloque SKIP viejo encontrado "
                    f"{len(old_hits)} veces, refusing to guess")
        i = old_hits[0]
        lines[i:i + len(old_lines)] = new_lines
        return (True, None)
    return (False,
            f"{path}: sub_824711B0: Guard-A ni SKIP ni RECOVER "
            f"(old={len(old_hits)}, new={len(new_hits)})")



def _migrate_b2_simple(path, lines):
    """Migracion R24 -> R26 del custom B2 de sub_82459F10 (recarga via
    *(r3+52) -> Simple-B2 `if (ctx.r29.u32 == 0) goto loc_82459F98;`).

    Solo actua si el fichero define sub_82459F10. El bloque viejo es el
    texto R24 (literal, solo para la migracion); el nuevo se deriva del
    custom actual de TARGETS_R24. Si esta el nuevo y falta el viejo, no
    hace nada (ya migrado). Si no esta ninguno, tampoco (fichero pristino:
    la Fase 2d insertara el nuevo). Cualquier otro estado es corrupto y
    devuelve error (fail-closed, cero ficheros modificados).
    Devuelve (changed, error)."""
    if "DEFINE_REX_FUNC(sub_82459F10)" not in "\n".join(lines):
        return (False, None)
    # R31: R24 tiene 2 customs (B2 + 62B88); seleccionar por tag exacto.
    b2 = [t for t in TARGETS_R24 if t[2] == 'sub_82459F10+59F10B-leave'][0]
    new_lines = b2[8].rstrip("\n").split("\n")
    old_lines = [
        '\t// GUARD_R24 sub_82459F10+59F10B-leave: holder nulo en sub_82459F10 (crash R23-1): *(this+0)==0 cuando el ctor sub_8242EAC8 no lo lleno (global 0x82CD7744==0, 26CF8==0 o Alloc(20) fallo); el Enter se salto en B1 pero el Leave leeria [r29+0] -> SIGSEGV en base+0. Se recarga el holder via el back-pointer del lazy (lazy+52 = this, ctor sub_824596A8, cola incondicional; holder = *(this+0)); si es 0 se salta el Leave (el Enter no corrio o corrio con critsec 0, y *(holder+0) solo lo escribe sub_8241AD10). r10 es scratch muerto tras 9F84 en ambos caminos.',
        '\tif (ctx.r3.u32 != 0) {',
        '\t\tctx.r10.u64 = REX_LOAD_U32(ctx.r3.u32 + 52);',
        '\t\tif (ctx.r10.u32 == 0) goto loc_82459F98;',
        '\t\tctx.r10.u64 = REX_LOAD_U32(ctx.r10.u32 + 0);',
        '\t\tif (ctx.r10.u32 == 0) goto loc_82459F98;',
        '\t}',
    ]
    old_hits = _find_block(lines, old_lines)
    new_hits = _find_block(lines, new_lines)
    if new_hits and not old_hits:
        return (False, None)  # ya migrado
    if not old_hits and not new_hits:
        return (False, None)  # pristino: la Fase 2d lo insertara
    if old_hits and not new_hits:
        if len(old_hits) != 1:
            return (False,
                    f"{path}: sub_82459F10 B2: bloque viejo encontrado "
                    f"{len(old_hits)} veces, refusing to guess")
        i = old_hits[0]
        lines[i:i + len(old_lines)] = new_lines
        return (True, None)
    return (False,
            f"{path}: sub_82459F10 B2: viejo y nuevo presentes "
            f"(old={len(old_hits)}, new={len(new_hits)})")


# Anclas propias (no siguen el patron estandar): func -> lineas Anchor-A
# (sin el comentario `// bl` ni la linea `ctx.lr`, que se anaden despues).
_MT_CUSTOM_ANCHOR_A = {

    "sub_82463830": [
        '\t// lwz r3,136(r3)',
        '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 136);',
        '\t// li r31,0',
        '\tctx.r31.s64 = 0;',
        '\t// lwz r10,-26272(r11)',
        '\tctx.r10.u64 = REX_LOAD_U32(r11.u32 + -26272);',
        '\t// stw r10,768(r1)',
        '\tREX_STORE_U32(ctx.r1.u32 + 768, ctx.r10.u32);',
    ],
    "sub_8247DCC8": [
        '\t// lwz r3,152(r3)',
        '\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 152);',
        '\t// li r29,1',
        '\tctx.r29.s64 = 1;',
        '\t// li r31,0',
        '\tctx.r31.s64 = 0;',
        '\t// lwz r10,-26272(r11)',
        '\tctx.r10.u64 = REX_LOAD_U32(r11.u32 + -26272);',
        '\t// mr r28,r31',
        '\tctx.r28.u64 = ctx.r31.u64;',
        '\t// stb r29,276(r30)',
        '\tREX_STORE_U8(ctx.r30.u32 + 276, ctx.r29.u8);',
        '\t// stw r31,96(r1)',
        '\tREX_STORE_U32(ctx.r1.u32 + 96, ctx.r31.u32);',
        '\t// stw r10,448(r1)',
        '\tREX_STORE_U32(ctx.r1.u32 + 448, ctx.r10.u32);',
    ],
}


def _migrate_62b88_r24(path, lines):
    """Fase 0d (R31): reemplaza el snippet estandar del ret-guard R24 de
    sub_82462B88 por el custom con restore (r31=0, r11=-32253).
    Estados (fail-closed, igual que _migrate_b2_simple):
      - solo-nuevo: no-op (ya migrado).
      - ninguno: no-op (pristino: Fase 2d insertara el custom directamente).
      - solo-viejo (exactamente una vez): reemplazar.
      - ambos: error.
    El texto viejo se deriva de _r24_snippet (sin hardcodear) y el nuevo
    del `custom` de la tupla R24 (asi el script es la unica fuente)."""
    func = 'sub_82462B88'
    if not any(f'DEFINE_REX_FUNC({func})' in l for l in lines):
        return False, None
    t = [x for x in TARGETS_R24 if x[2] == 'sub_82462B88+59F10'][0]
    # skip=None en la tupla (la etiqueta viene de new_label): derivar igual
    # que el strip script y que _migrate_85428_leak.
    sk = t[6] if t[6] is not None else t[7][0].rstrip('\n').rstrip(':')
    old = _r24_snippet(t[2], t[5], sk).rstrip('\n').split('\n')
    new = t[8].rstrip('\n').split('\n')
    txt = '\n'.join(lines)
    old_s, new_s = '\n'.join(old), '\n'.join(new)
    has_old, has_new = old_s in txt, new_s in txt
    if has_new and not has_old:
        return False, None
    if not has_old and not has_new:
        return False, None
    if has_old and has_new:
        return False, f'{path}: migracion 0d: snippet R24 62B88 viejo y nuevo presentes'
    if txt.count(old_s) != 1:
        return False, f'{path}: migracion 0d: snippet R24 62B88 viejo aparece {txt.count(old_s)} veces'
    lines[:] = txt.replace(old_s, new_s, 1).split('\n')
    return True, None


def _migrate_85428_leak(path, lines):
    """Fase 0e (R31): reemplaza los snippets estandar R26 (59F10) y R27
    (ARG136A) de sub_82485428 por los customs dtor-8BA00 (leak slot 132).
    Dos bloques independientes en el mismo fichero (.93.cpp); cada uno
    sigue los estados de _migrate_b2_simple (solo-nuevo: no-op; ninguno:
    no-op (pristino: Fases 2f/2g insertaran el custom); solo-viejo (1x):
    reemplazar; ambos: error). El texto viejo se deriva de
    _r26_snippet/_r27_snippet y el nuevo del `custom` de cada tupla."""
    func = 'sub_82485428'
    if not any(f'DEFINE_REX_FUNC({func})' in l for l in lines):
        return False, None
    changed = False
    for tup, fn in (
        ([x for x in TARGETS_R26 if x[2] == 'sub_82485428+59F10'][0], _r26_snippet),
        ([x for x in TARGETS_R27 if x[2] == 'sub_82485428+ARG136A'][0], _r27_snippet),
    ):
        tag = tup[2]
        skip = tup[6] if tup[6] is not None else tup[7][0].rstrip('\n').rstrip(':')
        old = fn(tag, tup[5], skip).rstrip('\n').split('\n')
        new = tup[8].rstrip('\n').split('\n')
        txt = '\n'.join(lines)
        old_s, new_s = '\n'.join(old), '\n'.join(new)
        has_old, has_new = old_s in txt, new_s in txt
        if has_new and not has_old:
            continue
        if not has_old and not has_new:
            continue
        if has_old and has_new:
            return False, f'{path}: migracion 0e: snippet {tag} viejo y nuevo presentes'
        if txt.count(old_s) != 1:
            return False, f'{path}: migracion 0e: snippet {tag} viejo aparece {txt.count(old_s)} veces'
        lines[:] = txt.replace(old_s, new_s, 1).split('\n')
        changed = True
    return changed, None


def mt_anchor_a(mt):
    """(lineas Anchor-A, indice tras el que se inserta Guard-A).

    Anchor-A: del comentario `// lwz` a la linea `ctx.lr`. Guard-A va
    DESPUES del `stw` (sitios con slot) o DESPUES de la carga (sin stw),
    nunca antes de la carga (DESIGN §9: el epilogo lee el slot)."""
    func, _fno, off, _kind, load_base, slot, lr, _d, _b, _v, _s, _n = mt
    if func in _MT_CUSTOM_ANCHOR_A:
        lines = list(_MT_CUSTOM_ANCHOR_A[func])
        insert_after = len(lines) - 1  # tras el stw
    elif slot is not None:
        lines = [
            f"\t// lwz r3,{off}({load_base})",
            f"\tctx.r3.u64 = REX_LOAD_U32(ctx.{load_base}.u32 + {off});",
            "\t// lwz r10,-26272(r11)",
            "\tctx.r10.u64 = REX_LOAD_U32(r11.u32 + -26272);",
            f"\t// stw r10,{slot}(r1)",
            f"\tREX_STORE_U32(ctx.r1.u32 + {slot}, ctx.r10.u32);",
        ]
        insert_after = len(lines) - 1  # tras el stw
    else:
        lines = [
            f"\t// lwz r3,{off}({load_base})",
            f"\tctx.r3.u64 = REX_LOAD_U32(ctx.{load_base}.u32 + {off});",
        ]
        insert_after = len(lines) - 1  # tras la carga
    lines += ["\t// bl 0x82461508", f"\tctx.lr = {lr};"]
    return lines, insert_after


def mt_anchor_b(mt):
    """Lineas Anchor-B (// bl + lr + call); Guard-B va tras la llamada."""
    return ["\t// bl 0x82461508", f"\tctx.lr = {mt[6]};",
            "\tsub_82461508(ctx, base);"]

FUNC_RE = re.compile(r"^DEFINE_REX_FUNC\((sub_[0-9A-F]+)\) \{$")
INCLUDE_RE = re.compile(r'^#include "(childoflight_funcs\.\d+\.h)"$')


def brace_delta(line):
    return line.count("{") - line.count("}")


# --- indice de funciones por fichero (ronda 32, fix del timeout #55) ---
# find_function_span() escaneaba el fichero entero con FUNC_RE.match por
# cada target: 445 targets x ~200 ficheros x ~38k lineas = miles de
# millones de matches. Medido en local: 9m59s en dry-run sobre el arbol
# generado, y el paso de CI (timeout-minutes: 10) lo mato a los 10m00s en
# el run #55 sin que fallara ninguna revision. El indice se construye en
# UNA pasada por fichero y las busquedas de funciones ausentes son O(1);
# se reconstruye cuando cambia la identidad o la longitud de lines (toda
# insercion la cambia; un rebind en Fase 0 cambia la identidad). Es seguro
# cachearlo: ninguna insercion ni reemplazo del script anade o quita una
# linea DEFINE_REX_FUNC (los snippets son bloques de guardia dentro de
# funciones; verificado por grep: solo FUNC_RE, find_function_span y 5
# chequeos `in` mencionan DEFINE_REX_FUNC). Solo se guarda el ULTIMO
# fichero (dos variables, no un dict) para no retener el arbol entero.
_CACHED_LINES = None
_CACHED_LEN = -1
_CACHED_NAMES = frozenset()


def _func_names(lines):
    """Nombres de las funciones DEFINE_REX_FUNC del fichero (cacheado)."""
    global _CACHED_LINES, _CACHED_LEN, _CACHED_NAMES
    if lines is not _CACHED_LINES or len(lines) != _CACHED_LEN:
        names = set()
        for line in lines:
            if line.startswith("DEFINE_REX_FUNC("):
                m = FUNC_RE.match(line)
                if m:
                    names.add(m.group(1))
        _CACHED_LINES = lines
        _CACHED_LEN = len(lines)
        _CACHED_NAMES = frozenset(names)
    return _CACHED_NAMES


def find_function_span(lines, name):
    """Return (start, end) line indices of DEFINE_REX_FUNC(name) {...}."""
    if name not in _func_names(lines):
        return None
    start = None
    for i, line in enumerate(lines):
        if not line.startswith("DEFINE_REX_FUNC("):
            continue
        m = FUNC_RE.match(line)
        if m and m.group(1) == name:
            start = i
            break
    if start is None:
        return None
    depth = 1
    for j in range(start + 1, len(lines)):
        depth += brace_delta(lines[j])
        if depth <= 0:
            return (start, j)
    return None


# --- migration from the R17 guard (ronda 18, parent catch, A2-R18-04) ---
# Two recoveries changed in R18: sub_824C9DA8's skip label (loc_824C9F8C ->
# loc_824C9FA0, A2-R18-01) and sub_824C5150's tail (the once-hook re-arm,
# A2-R18-02). A file guarded by the R17 script carries MARKER, so the plain
# "already applied" check would skip the whole file and the R18 fixes would
# never reach a tree guarded by the old script -- the local FULL build
# reuses its generated tree, and the tripwire only counts markers (22 either
# way), so nothing else would catch it. Same class as the R16 root cause
# (guard existed only in CI). The migration below replaces the old recovery
# text with the new one, verbatim, failing closed on any text it does not
# recognise.


def _find_block(lines, block_lines):
    """Start indices of every occurrence of block_lines as a contiguous run."""
    hits = []
    n = len(block_lines)
    for i in range(len(lines) - n + 1):
        if lines[i : i + n] == block_lines:
            hits.append(i)
    return hits


def _migrations():
    """(name, [old recoveries], new recovery) for the recoveries that changed.

    R24: the 5150 recovery changed twice (R17 -> R18 -> R24) and the 52F8
    recovery once (R19 -> R24), so each entry carries a LIST of old texts;
    exactly one of them (once) plus no new text means "migrate", the new
    text alone means "already migrated", anything else is corrupt.
    """
    return [
        ("sub_824C5150", [RECOVERY_5150_R17, RECOVERY_5150],
         RECOVERY_5150_R24),
        ("sub_824C52F8", [RECOVERY_52F8], RECOVERY_52F8_R24),
        ("sub_824C9DA8",
         [_before_v2("r27", "0x824C9F00", "loc_824C9F8C")],
         TARGETS["sub_824C9DA8"]["recovery"]),
    ]


def migrate_guard_file(path, text, eol, lines):
    """Upgrade a file guarded by an older script to the current recoveries.

    Returns the same tuple shape as guard_file. Only the changed recoveries
    are touched; every other target is left exactly as it is. A target
    whose function is not defined in this file is skipped. A target whose
    recovery is neither an old text nor the new text fails the whole run
    (exit 1) with zero files modified -- same atomicity rule as the fresh
    path."""
    migrated = set()
    for name, old_recs, new_rec in _migrations():
        if f"DEFINE_REX_FUNC({name})" not in text:
            continue
        new_lines = new_rec.rstrip("\n").split("\n")
        new_hits = _find_block(lines, new_lines)
        old_hits = []
        old_len = None
        for old_rec in old_recs:
            ol = old_rec.rstrip("\n").split("\n")
            h = _find_block(lines, ol)
            if h:
                old_hits += h
                old_len = len(ol)
        if new_hits and not old_hits:
            continue  # already migrated
        if old_hits and not new_hits:
            if len(old_hits) != 1:
                return (set(), False,
                        f"{path}: {name}: old recovery found "
                        f"{len(old_hits)} times, refusing to guess",
                        None)
            i = old_hits[0]
            lines[i : i + old_len] = new_lines
            migrated.add(name)
            continue
        return (set(), False,
                f"{path}: {name}: recovery is neither an old text nor "
                f"the new text (old={len(old_hits)}, new={len(new_hits)})",
                None)
    if not migrated:
        return (set(), True, None, None)
    return (migrated, False, None, eol.join(lines))


# --- RONDA 21: nuevo guard_file + main (reemplazan a los de R15-R19) ---
# Cambios: (1) la deteccion de "ya aplicado" es POR TARGET, no por
# fichero (un fichero con la guardia vieja recibe sus targets MT nuevos
# en el mismo pase); (2) los targets MT se aplican por sitio con
# verificacion de ancla exactamente-una-vez y de skip label; (3) el
# DECLARE de sub_82434368 se inserta solo si falta en el fichero Y en su
# header hermano; (4) main() exige los 11 targets viejos Y los 62 MT.


def _recovery_present(body, spec):
    """True si el recovery del target viejo esta integro en el cuerpo."""
    recs = spec.get("recoveries")
    if recs is None:
        recs = [spec["recovery"]]
    for rec in recs:
        if not _find_block(body, rec.rstrip("\n").split("\n")):
            return False
    return True


def _insert_declare(lines, decl):
    """Inserta decl tras el #include de childoflight_funcs.N.h.

    Devuelve True si inserto, False si ya estaba. Falla cerrado (ValueError)
    si no hay include."""
    if decl in "\n".join(lines):
        return False
    for i, line in enumerate(lines):
        if INCLUDE_RE.match(line):
            lines.insert(i + 1, decl)
            return True
    raise ValueError("no childoflight_funcs.N.h include found")


def guard_file(path, dry_run):
    """Aplica las guardias viejas, MT, R22, R23, R24, R25, R26, R27,
    R28, R30, R31, R32 y R38 para los targets presentes en el fichero.
    Devuelve (found_old, found_mt, found_r22, found_r23, found_r24,
    found_r25, found_r26, found_r27, found_r28, found_r30, found_r31,
    found_r32, found_r38, error, new_text).

    found_old: nombres de TARGETS viejos encontrados (aplicados ahora o ya
    aplicados). found_mt: tags de TARGETS_MT encontrados. new_text es None
    cuando el fichero no cambio. La funcion NUNCA escribe a disco (ronda
    17, A2-R17-04): main() escribe solo despues de que TODOS los ficheros
    pasen y todos los targets se encuentren."""
    with open(path, encoding="utf-8", errors="surrogateescape",
              newline="") as f:
        text = f.read()
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(eol)
    found_old = set()
    found_mt = set()
    found_r22 = set()
    found_r23 = set()
    found_r24 = set()
    found_r25 = set()
    found_r26 = set()
    found_r27 = set()
    found_r28 = set()
    found_r30 = set()
    found_r31 = set()
    found_r32 = set()
    found_r38 = set()
    changed = False
    # --- Fase 0: migracion R17 -> R18 (solo si MARKER presente) ---
    if MARKER in text:
        migrated, _already, error, new_text = migrate_guard_file(
            path, text, eol, lines)
        if error:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), error, None)
        if new_text is not None:
            lines = new_text.split(eol)
            text = new_text
            changed = True
            found_old |= migrated
    # --- Fase 0b: migracion R21 -> R22 de sub_824711B0+168 ---
    if MT_MARKER in text:
        migrated, error = _migrate_711b0(path, lines)
        if error:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), error, None)
        if migrated:
            changed = True
    # --- Fase 0c: migracion R24 -> R26 del custom B2 (recarga -> simple) ---
    if R24_MARKER in text:
        migrated, error = _migrate_b2_simple(path, lines)
        if error:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), error, None)
        if migrated:
            changed = True
    # --- Fase 0d: migracion R24 -> R31 del custom 62B88 (restore r31/r11) ---
    if R24_MARKER in text:
        migrated, error = _migrate_62b88_r24(path, lines)
        if error:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), error, None)
        if migrated:
            # Igual que el bloque 0c: la migracion modifica `lines` in
            # place; marcar changed para que guard_file escriba new_text.
            # Sin esto la migracion se descartaba en silencio (new_text
            # None aunque la migracion devolviera True).
            changed = True
            found_r24.add("sub_82462B88+59F10")
    # --- Fase 0e: migracion R26/R27 -> R31 del leak 85428 (dtor 8BA00) ---
    if R26_MARKER in text or R27_MARKER in text:
        migrated, error = _migrate_85428_leak(path, lines)
        if error:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), error, None)
        if migrated:
            # Igual que el bloque 0c (ver 0d): marcar changed.
            changed = True
            found_r26.add("sub_82485428+59F10")
            found_r27.add("sub_82485428+ARG136A")
    # --- Fase 1: targets viejos (por target, no por fichero) ---
    for name, spec in TARGETS.items():
        span = find_function_span(lines, name)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        body_text = "\n".join(body)
        if MARKER in body_text and not _recovery_present(body, spec):
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {name}: marcador viejo presente pero el "
                    "recovery no esta integro (estado corrupto, no se "
                    "adivina)",
                    None)
        if _recovery_present(body, spec):
            if spec.get("label") is not None:
                label = spec["label"].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {name}: recovery presente pero falta "
                            f"la etiqueta {label} (estado corrupto)",
                            None)
            found_old.add(name)
            continue
        # Aplicacion fresca (logica R15-R19, sin cambios).
        recoveries = spec.get("recoveries")
        if recoveries is None:
            recoveries = [spec["recovery"]] * len(spec["anchors"])
        for anchor_text, recovery in zip(spec["anchors"], recoveries):
            span = find_function_span(lines, name)
            start, end = span
            body = lines[start:end + 1]
            anchor_lines = anchor_text.rstrip("\n").split("\n")
            idx = None
            for i in range(len(body) - len(anchor_lines) + 1):
                if body[i:i + len(anchor_lines)] == anchor_lines:
                    idx = i
                    break
            if idx is None:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {name}: anchor not found verbatim -- "
                        "codegen output changed, refusing to guess",
                        None)
            if spec["mode"] == "before":
                insert_at = start + idx
            else:
                insert_at = start + idx + spec["insert_after_anchor_line"]
            lines[insert_at:insert_at] = recovery.rstrip("\n").split("\n")
            changed = True
            found_old.add(name)
        if spec.get("label") is not None:
            span = find_function_span(lines, name)
            start, end = span
            body = lines[start:end + 1]
            label_lines = spec["label_anchor"].rstrip("\n").split("\n")
            lidx = None
            for i in range(len(body) - len(label_lines) + 1):
                if body[i:i + len(label_lines)] == label_lines:
                    lidx = i
                    break
            if lidx is None:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {name}: label anchor not found verbatim",
                        None)
            label_at = start + lidx + 1  # before `// addi r1,r1,128`
            lines[label_at:label_at] = [spec["label"].rstrip("\n")]
    # --- Fase 2: targets MT (por sitio, no por fichero) ---
    for mt in TARGETS_MT:
        func = mt[0]
        tag = _mt_tag(mt)
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if MT_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if mt[11] is not None:
                label = mt[11][0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({mt[3]}): tag MT presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_mt.add(tag)
            continue
        # Anclas: exactamente una vez cada una en la funcion.
        a_lines, a_insert = mt_anchor_a(mt)
        b_lines = mt_anchor_b(mt)
        if len(_find_block(body, a_lines)) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({mt[3]}): ancla-A MT no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        if len(_find_block(body, b_lines)) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({mt[3]}): ancla-B MT no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        if mt[11] is not None:
            label, anchor_lines, label_after = mt[11]
            if any(l.strip() == label.rstrip("\n") for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({mt[3]}): etiqueta nueva "
                        f"{label.strip()} ya existe sin tag MT (estado "
                        "corrupto)",
                        None)
            if len(_find_block(body, list(anchor_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({mt[3]}): label_anchor no casa "
                        "exactamente una vez",
                        None)
        else:
            skip = mt[10]
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({mt[3]}): skip label {skip} "
                        "not found in function",
                        None)
        # Guard-A (tras el stw o tras la carga; nunca antes de la carga).
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, a_lines)[0]
        ga = mt_guard_a(mt).rstrip("\n").split("\n")
        lines[start + idx + a_insert + 1:start + idx + a_insert + 1] = ga
        changed = True
        # Guard-B (tras la llamada a 61508). Si la linea siguiente a la
        # llamada ya lleva un bloque MT sin este tag, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, b_lines)[0]
        after_call = start + idx + len(b_lines)
        if after_call < len(lines) and MT_MARKER in lines[after_call]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({mt[3]}): hay un bloque MT tras la "
                    "llamada sin este tag (estado corrupto)",
                    None)
        gb = mt_guard_b(mt).rstrip("\n").split("\n")
        lines[after_call:after_call] = gb
        changed = True
        # Etiqueta nueva si la hay (tras label_after lineas del ancla).
        if mt[11] is not None:
            label, anchor_lines, label_after = mt[11]
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(anchor_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_mt.add(tag)
    # --- Fase 2b: targets R22 (insercion unica por sitio) ---
    for r22 in TARGETS_R22:
        func, _fno, tag, anchor_lines, insert_after, reg, skip, new_label = r22
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if R22_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if new_label is not None:
                label = new_label[0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): tag R22 presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_r22.add(tag)
            continue
        # Ancla: exactamente una vez en la funcion.
        if len(_find_block(body, list(anchor_lines))) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): ancla R22 no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        label_exists = False
        if new_label is not None:
            label, la_lines, label_after = new_label
            label_stripped = label.rstrip("\n")
            if any(l.strip() == label_stripped for l in body):
                # La etiqueta puede venir de un target hermano R22 de la
                # misma funcion que comparte skip (p. ej. SIB1/SIB2, o las
                # dos llamadas de 77740): solo es legitima si el tag de
                # ese hermano ya esta en el cuerpo.
                sib_tags = [t[2] for t in TARGETS_R22
                            if t[0] == func and t[7] is not None
                            and t[7][0].rstrip("\n") == label_stripped
                            and t[2] != tag]
                if not any(R22_MARKER + " " + st in "\n".join(body)
                           for st in sib_tags):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): etiqueta nueva "
                            f"{label.strip()} ya existe sin tag R22 (estado "
                            "corrupto)",
                            None)
                label_exists = True
            elif len(_find_block(body, list(la_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): label_anchor R22 no casa "
                        "exactamente una vez",
                        None)
            skip = label_stripped.rstrip(":")
        else:
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): skip label {skip} "
                        "not found in function",
                        None)
        # Insercion (tras `insert_after` lineas del ancla). Si la linea
        # siguiente ya lleva un bloque R22, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, list(anchor_lines))[0]
        insert_at = start + idx + insert_after
        if insert_at < len(lines) and R22_MARKER in lines[insert_at]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): hay un bloque R22 en el "
                    "punto de insercion sin este tag (estado corrupto)",
                    None)
        snippet = _r22_snippet(tag, reg, skip).rstrip("\n").split("\n")
        lines[insert_at:insert_at] = snippet
        changed = True
        # Etiqueta nueva si la hay y no la puso ya un hermano (tras
        # label_after lineas del ancla).
        if new_label is not None and not label_exists:
            label, la_lines, label_after = new_label
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(la_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_r22.add(tag)
    # --- Fase 2c: targets R23 (insercion unica por sitio) ---
    for r23 in TARGETS_R23:
        func, _fno, tag, anchor_lines, insert_after, reg, skip, new_label = r23
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if R23_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if new_label is not None:
                label = new_label[0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): tag R23 presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_r23.add(tag)
            continue
        # Ancla: exactamente una vez en la funcion.
        if len(_find_block(body, list(anchor_lines))) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): ancla R23 no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        label_exists = False
        if new_label is not None:
            label, la_lines, label_after = new_label
            label_stripped = label.rstrip("\n")
            if any(l.strip() == label_stripped for l in body):
                # La etiqueta puede venir de un target hermano R23 de la
                # misma funcion que comparte skip (p. ej. SIB1/SIB2, o las
                # dos llamadas de 77740): solo es legitima si el tag de
                # ese hermano ya esta en el cuerpo.
                sib_tags = [t[2] for t in TARGETS_R23
                            if t[0] == func and t[7] is not None
                            and t[7][0].rstrip("\n") == label_stripped
                            and t[2] != tag]
                if not any(R23_MARKER + " " + st in "\n".join(body)
                           for st in sib_tags):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): etiqueta nueva "
                            f"{label.strip()} ya existe sin tag R23 (estado "
                            "corrupto)",
                            None)
                label_exists = True
            elif len(_find_block(body, list(la_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): label_anchor R23 no casa "
                        "exactamente una vez",
                        None)
            skip = label_stripped.rstrip(":")
        else:
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): skip label {skip} "
                        "not found in function",
                        None)
        # Insercion (tras `insert_after` lineas del ancla). Si la linea
        # siguiente ya lleva un bloque R23, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, list(anchor_lines))[0]
        insert_at = start + idx + insert_after
        if insert_at < len(lines) and R23_MARKER in lines[insert_at]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): hay un bloque R23 en el "
                    "punto de insercion sin este tag (estado corrupto)",
                    None)
        snippet = _r23_snippet(tag, reg, skip).rstrip("\n").split("\n")
        lines[insert_at:insert_at] = snippet
        changed = True
        # Etiqueta nueva si la hay y no la puso ya un hermano (tras
        # label_after lineas del ancla).
        if new_label is not None and not label_exists:
            label, la_lines, label_after = new_label
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(la_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_r23.add(tag)
    # --- Fase 2d: targets R24 (insercion unica por sitio) ---
    for r24 in TARGETS_R24:
        func, _fno, tag, anchor_lines, insert_after, reg, skip, new_label, custom = r24
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if R24_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if new_label is not None:
                label = new_label[0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): tag R24 presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_r24.add(tag)
            continue
        # Ancla: exactamente una vez en la funcion.
        if len(_find_block(body, list(anchor_lines))) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): ancla R24 no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        label_exists = False
        if new_label is not None:
            label, la_lines, label_after = new_label
            label_stripped = label.rstrip("\n")
            if any(l.strip() == label_stripped for l in body):
                # La etiqueta puede venir de un target hermano R24 de la
                # misma funcion que comparte skip (p. ej. SIB1/SIB2, o las
                # dos llamadas de 77740): solo es legitima si el tag de
                # ese hermano ya esta en el cuerpo.
                sib_tags = [t[2] for t in TARGETS_R24
                            if t[0] == func and t[7] is not None
                            and t[7][0].rstrip("\n") == label_stripped
                            and t[2] != tag]
                if not any(R24_MARKER + " " + st in "\n".join(body)
                           for st in sib_tags):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): etiqueta nueva "
                            f"{label.strip()} ya existe sin tag R24 (estado "
                            "corrupto)",
                            None)
                label_exists = True
            elif len(_find_block(body, list(la_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): label_anchor R24 no casa "
                        "exactamente una vez",
                        None)
            skip = label_stripped.rstrip(":")
        else:
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): skip label {skip} "
                        "not found in function",
                        None)
        # Insercion (tras `insert_after` lineas del ancla). Si la linea
        # siguiente ya lleva un bloque R24, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, list(anchor_lines))[0]
        insert_at = start + idx + insert_after
        if insert_at < len(lines) and R24_MARKER in lines[insert_at]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): hay un bloque R24 en el "
                    "punto de insercion sin este tag (estado corrupto)",
                    None)
        snippet = (custom if custom is not None else _r24_snippet(tag, reg, skip)).rstrip("\n").split("\n")
        lines[insert_at:insert_at] = snippet
        changed = True
        # Etiqueta nueva si la hay y no la puso ya un hermano (tras
        # label_after lineas del ancla).
        if new_label is not None and not label_exists:
            label, la_lines, label_after = new_label
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(la_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_r24.add(tag)
    # --- Fase 2e: targets R25 (insercion unica por sitio) ---
    for r25 in TARGETS_R25:
        func, _fno, tag, anchor_lines, insert_after, reg, skip, new_label, custom = r25
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if R25_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if new_label is not None:
                label = new_label[0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): tag R25 presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_r25.add(tag)
            continue
        # Ancla: exactamente una vez en la funcion.
        if len(_find_block(body, list(anchor_lines))) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): ancla R25 no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        label_exists = False
        if new_label is not None:
            label, la_lines, label_after = new_label
            label_stripped = label.rstrip("\n")
            if any(l.strip() == label_stripped for l in body):
                # La etiqueta puede venir de un target hermano R25 de la
                # misma funcion que comparte skip (p. ej. SIB1/SIB2, o las
                # dos llamadas de 77740): solo es legitima si el tag de
                # ese hermano ya esta en el cuerpo.
                sib_tags = [t[2] for t in TARGETS_R25
                            if t[0] == func and t[7] is not None
                            and t[7][0].rstrip("\n") == label_stripped
                            and t[2] != tag]
                if not any(R25_MARKER + " " + st in "\n".join(body)
                           for st in sib_tags):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): etiqueta nueva "
                            f"{label.strip()} ya existe sin tag R25 (estado "
                            "corrupto)",
                            None)
                label_exists = True
            elif len(_find_block(body, list(la_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): label_anchor R25 no casa "
                        "exactamente una vez",
                        None)
            skip = label_stripped.rstrip(":")
        else:
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): skip label {skip} "
                        "not found in function",
                        None)
        # Insercion (tras `insert_after` lineas del ancla). Si la linea
        # siguiente ya lleva un bloque R25, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, list(anchor_lines))[0]
        insert_at = start + idx + insert_after
        if insert_at < len(lines) and R25_MARKER in lines[insert_at]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): hay un bloque R25 en el "
                    "punto de insercion sin este tag (estado corrupto)",
                    None)
        snippet = (custom if custom is not None else _r25_snippet(tag, reg, skip)).rstrip("\n").split("\n")
        lines[insert_at:insert_at] = snippet
        changed = True
        # Etiqueta nueva si la hay y no la puso ya un hermano (tras
        # label_after lineas del ancla).
        if new_label is not None and not label_exists:
            label, la_lines, label_after = new_label
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(la_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_r25.add(tag)
    # --- Fase 2f: targets R26 (insercion unica por sitio) ---
    for r26 in TARGETS_R26:
        func, _fno, tag, anchor_lines, insert_after, reg, skip, new_label, custom = r26
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if R26_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if new_label is not None:
                label = new_label[0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): tag R26 presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_r26.add(tag)
            continue
        # Ancla: exactamente una vez en la funcion.
        if len(_find_block(body, list(anchor_lines))) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): ancla R26 no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        label_exists = False
        if new_label is not None:
            label, la_lines, label_after = new_label
            label_stripped = label.rstrip("\n")
            if any(l.strip() == label_stripped for l in body):
                # La etiqueta puede venir de un target hermano R26 de la
                # misma funcion que comparte skip (p. ej. SIB1/SIB2, o las
                # dos llamadas de 77740): solo es legitima si el tag de
                # ese hermano ya esta en el cuerpo.
                sib_tags = [t[2] for t in TARGETS_R26
                            if t[0] == func and t[7] is not None
                            and t[7][0].rstrip("\n") == label_stripped
                            and t[2] != tag]
                if not any(R26_MARKER + " " + st in "\n".join(body)
                           for st in sib_tags):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): etiqueta nueva "
                            f"{label.strip()} ya existe sin tag R26 (estado "
                            "corrupto)",
                            None)
                label_exists = True
            elif len(_find_block(body, list(la_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): label_anchor R26 no casa "
                        "exactamente una vez",
                        None)
            skip = label_stripped.rstrip(":")
        else:
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): skip label {skip} "
                        "not found in function",
                        None)
        # Insercion (tras `insert_after` lineas del ancla). Si la linea
        # siguiente ya lleva un bloque R26, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, list(anchor_lines))[0]
        insert_at = start + idx + insert_after
        if insert_at < len(lines) and R26_MARKER in lines[insert_at]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): hay un bloque R26 en el "
                    "punto de insercion sin este tag (estado corrupto)",
                    None)
        snippet = (custom if custom is not None else _r26_snippet(tag, reg, skip)).rstrip("\n").split("\n")
        lines[insert_at:insert_at] = snippet
        changed = True
        # Etiqueta nueva si la hay y no la puso ya un hermano (tras
        # label_after lineas del ancla).
        if new_label is not None and not label_exists:
            label, la_lines, label_after = new_label
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(la_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_r26.add(tag)
    # --- Fase 2g: targets R27 (insercion unica por sitio) ---
    for r27 in TARGETS_R27:
        func, _fno, tag, anchor_lines, insert_after, reg, skip, new_label, custom = r27
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if R27_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if new_label is not None:
                label = new_label[0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): tag R27 presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_r27.add(tag)
            continue
        # Ancla: exactamente una vez en la funcion.
        if len(_find_block(body, list(anchor_lines))) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): ancla R27 no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        label_exists = False
        if new_label is not None:
            label, la_lines, label_after = new_label
            label_stripped = label.rstrip("\n")
            if any(l.strip() == label_stripped for l in body):
                # La etiqueta puede venir de un target hermano R27 de la
                # misma funcion que comparte skip (p. ej. SIB1/SIB2, o las
                # dos llamadas de 77740): solo es legitima si el tag de
                # ese hermano ya esta en el cuerpo.
                sib_tags = [t[2] for t in TARGETS_R27
                            if t[0] == func and t[7] is not None
                            and t[7][0].rstrip("\n") == label_stripped
                            and t[2] != tag]
                if not any(R27_MARKER + " " + st in "\n".join(body)
                           for st in sib_tags):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): etiqueta nueva "
                            f"{label.strip()} ya existe sin tag R27 (estado "
                            "corrupto)",
                            None)
                label_exists = True
            elif len(_find_block(body, list(la_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): label_anchor R27 no casa "
                        "exactamente una vez",
                        None)
            skip = label_stripped.rstrip(":")
        else:
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): skip label {skip} "
                        "not found in function",
                        None)
        # Insercion (tras `insert_after` lineas del ancla). Si la linea
        # siguiente ya lleva un bloque R27, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, list(anchor_lines))[0]
        insert_at = start + idx + insert_after
        if insert_at < len(lines) and R27_MARKER in lines[insert_at]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): hay un bloque R27 en el "
                    "punto de insercion sin este tag (estado corrupto)",
                    None)
        snippet = (custom if custom is not None else _r27_snippet(tag, reg, skip)).rstrip("\n").split("\n")
        lines[insert_at:insert_at] = snippet
        changed = True
        # Etiqueta nueva si la hay y no la puso ya un hermano (tras
        # label_after lineas del ancla).
        if new_label is not None and not label_exists:
            label, la_lines, label_after = new_label
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(la_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_r27.add(tag)
    # --- Fase 2h: targets R28 (insercion unica por sitio) ---
    for r28 in TARGETS_R28:
        func, _fno, tag, anchor_lines, insert_after, reg, skip, new_label, custom = r28
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if R28_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if new_label is not None:
                label = new_label[0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): tag R28 presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_r28.add(tag)
            continue
        # Ancla: exactamente una vez en la funcion.
        if len(_find_block(body, list(anchor_lines))) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): ancla R28 no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        label_exists = False
        if new_label is not None:
            label, la_lines, label_after = new_label
            label_stripped = label.rstrip("\n")
            if any(l.strip() == label_stripped for l in body):
                # La etiqueta puede venir de un target hermano R28 de la
                # misma funcion que comparte skip (p. ej. SIB1/SIB2, o las
                # dos llamadas de 77740): solo es legitima si el tag de
                # ese hermano ya esta en el cuerpo.
                sib_tags = [t[2] for t in TARGETS_R28
                            if t[0] == func and t[7] is not None
                            and t[7][0].rstrip("\n") == label_stripped
                            and t[2] != tag]
                if not any(R28_MARKER + " " + st in "\n".join(body)
                           for st in sib_tags):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): etiqueta nueva "
                            f"{label.strip()} ya existe sin tag R28 (estado "
                            "corrupto)",
                            None)
                label_exists = True
            elif len(_find_block(body, list(la_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): label_anchor R28 no casa "
                        "exactamente una vez",
                        None)
            skip = label_stripped.rstrip(":")
        else:
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): skip label {skip} "
                        "not found in function",
                        None)
        # Insercion (tras `insert_after` lineas del ancla). Si la linea
        # siguiente ya lleva un bloque R28, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, list(anchor_lines))[0]
        insert_at = start + idx + insert_after
        if insert_at < len(lines) and R28_MARKER in lines[insert_at]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): hay un bloque R28 en el "
                    "punto de insercion sin este tag (estado corrupto)",
                    None)
        snippet = (custom if custom is not None else _r28_snippet(tag, reg, skip)).rstrip("\n").split("\n")
        lines[insert_at:insert_at] = snippet
        changed = True
        # Etiqueta nueva si la hay y no la puso ya un hermano (tras
        # label_after lineas del ancla).
        if new_label is not None and not label_exists:
            label, la_lines, label_after = new_label
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(la_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_r28.add(tag)
    # --- Fase 2i: targets R30 (insercion unica por sitio) ---
    for r30 in TARGETS_R30:
        func, _fno, tag, anchor_lines, insert_after, reg, skip, new_label, custom = r30
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if R30_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if new_label is not None:
                label = new_label[0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): tag R30 presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_r30.add(tag)
            continue
        # Ancla: exactamente una vez en la funcion.
        if len(_find_block(body, list(anchor_lines))) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): ancla R30 no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        label_exists = False
        if new_label is not None:
            label, la_lines, label_after = new_label
            label_stripped = label.rstrip("\n")
            if any(l.strip() == label_stripped for l in body):
                # La etiqueta puede venir de un target hermano R30 de la
                # misma funcion que comparte skip (p. ej. SIB1/SIB2, o las
                # dos llamadas de 77740): solo es legitima si el tag de
                # ese hermano ya esta en el cuerpo.
                sib_tags = [t[2] for t in TARGETS_R30
                            if t[0] == func and t[7] is not None
                            and t[7][0].rstrip("\n") == label_stripped
                            and t[2] != tag]
                if not any(R30_MARKER + " " + st in "\n".join(body)
                           for st in sib_tags):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): etiqueta nueva "
                            f"{label.strip()} ya existe sin tag R30 (estado "
                            "corrupto)",
                            None)
                label_exists = True
            elif len(_find_block(body, list(la_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): label_anchor R30 no casa "
                        "exactamente una vez",
                        None)
            skip = label_stripped.rstrip(":")
        else:
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): skip label {skip} "
                        "not found in function",
                        None)
        # Insercion (tras `insert_after` lineas del ancla). Si la linea
        # siguiente ya lleva un bloque R30, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, list(anchor_lines))[0]
        insert_at = start + idx + insert_after
        if insert_at < len(lines) and R30_MARKER in lines[insert_at]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): hay un bloque R30 en el "
                    "punto de insercion sin este tag (estado corrupto)",
                    None)
        snippet = (custom if custom is not None else _r30_snippet(tag, reg, skip)).rstrip("\n").split("\n")
        lines[insert_at:insert_at] = snippet
        changed = True
        # Etiqueta nueva si la hay y no la puso ya un hermano (tras
        # label_after lineas del ancla).
        if new_label is not None and not label_exists:
            label, la_lines, label_after = new_label
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(la_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_r30.add(tag)
    # --- Fase 2j: targets R31 (insercion unica por sitio) ---
    for r31 in TARGETS_R31:
        func, _fno, tag, anchor_lines, insert_after, reg, skip, new_label, custom = r31
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if R31_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if new_label is not None:
                label = new_label[0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): tag R31 presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_r31.add(tag)
            continue
        # Ancla: exactamente una vez en la funcion.
        if len(_find_block(body, list(anchor_lines))) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): ancla R31 no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        label_exists = False
        if new_label is not None:
            label, la_lines, label_after = new_label
            label_stripped = label.rstrip("\n")
            if any(l.strip() == label_stripped for l in body):
                # La etiqueta puede venir de un target hermano R31 de la
                # misma funcion que comparte skip (p. ej. SIB1/SIB2, o las
                # dos llamadas de 77740): solo es legitima si el tag de
                # ese hermano ya esta en el cuerpo.
                sib_tags = [t[2] for t in TARGETS_R31
                            if t[0] == func and t[7] is not None
                            and t[7][0].rstrip("\n") == label_stripped
                            and t[2] != tag]
                if not any(R31_MARKER + " " + st in "\n".join(body)
                           for st in sib_tags):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): etiqueta nueva "
                            f"{label.strip()} ya existe sin tag R31 (estado "
                            "corrupto)",
                            None)
                label_exists = True
            elif len(_find_block(body, list(la_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): label_anchor R31 no casa "
                        "exactamente una vez",
                        None)
            skip = label_stripped.rstrip(":")
        else:
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): skip label {skip} "
                        "not found in function",
                        None)
        # Insercion (tras `insert_after` lineas del ancla). Si la linea
        # siguiente ya lleva un bloque R31, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, list(anchor_lines))[0]
        insert_at = start + idx + insert_after
        if insert_at < len(lines) and R31_MARKER in lines[insert_at]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): hay un bloque R31 en el "
                    "punto de insercion sin este tag (estado corrupto)",
                    None)
        snippet = (custom if custom is not None else _r31_snippet(tag, reg, skip)).rstrip("\n").split("\n")
        lines[insert_at:insert_at] = snippet
        changed = True
        # Etiqueta nueva si la hay y no la puso ya un hermano (tras
        # label_after lineas del ancla).
        if new_label is not None and not label_exists:
            label, la_lines, label_after = new_label
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(la_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_r31.add(tag)
    # --- Fase 2k: targets R32 (insercion unica por sitio) ---
    for r32 in TARGETS_R32:
        func, _fno, tag, anchor_lines, insert_after, reg, skip, new_label, custom = r32
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if R32_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if new_label is not None:
                label = new_label[0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): tag R32 presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_r32.add(tag)
            continue
        # Ancla: exactamente una vez en la funcion.
        if len(_find_block(body, list(anchor_lines))) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): ancla R32 no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        label_exists = False
        if new_label is not None:
            label, la_lines, label_after = new_label
            label_stripped = label.rstrip("\n")
            if any(l.strip() == label_stripped for l in body):
                # La etiqueta puede venir de un target hermano R32 de la
                # misma funcion que comparte skip (p. ej. SIB1/SIB2, o las
                # dos llamadas de 77740): solo es legitima si el tag de
                # ese hermano ya esta en el cuerpo.
                sib_tags = [t[2] for t in TARGETS_R32
                            if t[0] == func and t[7] is not None
                            and t[7][0].rstrip("\n") == label_stripped
                            and t[2] != tag]
                if not any(R32_MARKER + " " + st in "\n".join(body)
                           for st in sib_tags):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): etiqueta nueva "
                            f"{label.strip()} ya existe sin tag R32 (estado "
                            "corrupto)",
                            None)
                label_exists = True
            elif len(_find_block(body, list(la_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): label_anchor R32 no casa "
                        "exactamente una vez",
                        None)
            skip = label_stripped.rstrip(":")
        else:
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): skip label {skip} "
                        "not found in function",
                        None)
        # Insercion (tras `insert_after` lineas del ancla). Si la linea
        # siguiente ya lleva un bloque R32, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, list(anchor_lines))[0]
        insert_at = start + idx + insert_after
        if insert_at < len(lines) and R32_MARKER in lines[insert_at]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): hay un bloque R32 en el "
                    "punto de insercion sin este tag (estado corrupto)",
                    None)
        snippet = (custom if custom is not None else _r32_snippet(tag, reg, skip)).rstrip("\n").split("\n")
        lines[insert_at:insert_at] = snippet
        changed = True
        # Etiqueta nueva si la hay y no la puso ya un hermano (tras
        # label_after lineas del ancla).
        if new_label is not None and not label_exists:
            label, la_lines, label_after = new_label
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(la_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_r32.add(tag)
    # --- Fase 2l: targets R38 (arreglo capa 1 + observacion G1) ---
    # Mismo mecanismo que la Fase 2k (insercion unica por sitio, ancla
    # exacta una vez, etiqueta nueva o existente, fail-closed). Los
    # snippets son todos custom (el arreglo es un goto a la puerta C y
    # los G1 son logs REXLOG_INFO solo-cuando-cambia); _r38_snippet solo
    # existe para un futuro target standard.
    for r38 in TARGETS_R38:
        func, _fno, tag, anchor_lines, insert_after, reg, skip, new_label, custom = r38
        span = find_function_span(lines, func)
        if span is None:
            continue  # el target vive en otro fichero del glob
        start, end = span
        body = lines[start:end + 1]
        if R38_MARKER + " " + tag in "\n".join(body):
            # Ya aplicado: verificar la etiqueta nueva si la hay.
            if new_label is not None:
                label = new_label[0].rstrip("\n")
                if not any(l.strip() == label for l in body):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): tag R38 presente "
                            f"pero falta la etiqueta {label}",
                            None)
            found_r38.add(tag)
            continue
        # Ancla: exactamente una vez en la funcion.
        if len(_find_block(body, list(anchor_lines))) != 1:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): ancla R38 no casa "
                    "exactamente una vez -- codegen output changed, "
                    "refusing to guess",
                    None)
        # Skip label: existente (debe estar en la funcion) o nueva
        # (su label_anchor exactamente una vez, la etiqueta aun no existe).
        label_exists = False
        if new_label is not None:
            label, la_lines, label_after = new_label
            label_stripped = label.rstrip("\n")
            if any(l.strip() == label_stripped for l in body):
                # La etiqueta puede venir de un target hermano R38 de la
                # misma funcion que comparte skip: solo es legitima si el
                # tag de ese hermano ya esta en el cuerpo.
                sib_tags = [t[2] for t in TARGETS_R38
                            if t[0] == func and t[7] is not None
                            and t[7][0].rstrip("\n") == label_stripped
                            and t[2] != tag]
                if not any(R38_MARKER + " " + st in "\n".join(body)
                           for st in sib_tags):
                    return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                            f"{path}: {func} ({tag}): etiqueta nueva "
                            f"{label.strip()} ya existe sin tag R38 (estado "
                            "corrupto)",
                            None)
                label_exists = True
            elif len(_find_block(body, list(la_lines))) != 1:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): label_anchor R38 no casa "
                        "exactamente una vez",
                        None)
            skip = label_stripped.rstrip(":")
        else:
            if not any(l.strip() == skip + ":" for l in body):
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: {func} ({tag}): skip label {skip} "
                        "not found in function",
                        None)
        # Insercion (tras `insert_after` lineas del ancla). Si la linea
        # siguiente ya lleva un bloque R38, es estado corrupto.
        span = find_function_span(lines, func)
        start, end = span
        body = lines[start:end + 1]
        idx = _find_block(body, list(anchor_lines))[0]
        insert_at = start + idx + insert_after
        if insert_at < len(lines) and R38_MARKER in lines[insert_at]:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: {func} ({tag}): hay un bloque R38 en el "
                    "punto de insercion sin este tag (estado corrupto)",
                    None)
        snippet = (custom if custom is not None else _r38_snippet(tag, reg, skip)).rstrip("\n").split("\n")
        lines[insert_at:insert_at] = snippet
        changed = True
        # Etiqueta nueva si la hay y no la puso ya un hermano (tras
        # label_after lineas del ancla).
        if new_label is not None and not label_exists:
            label, la_lines, label_after = new_label
            span = find_function_span(lines, func)
            start, end = span
            body = lines[start:end + 1]
            lidx = _find_block(body, list(la_lines))[0]
            lines[start + lidx + label_after:start + lidx + label_after] = [
                label.rstrip("\n")]
            changed = True
        found_r38.add(tag)
    # --- Fase 3: DECLAREs ---
    if found_old:
        # sub_8242EAC8 no esta declarado en los headers de los ficheros
        # viejos (solo en childoflight_funcs.23.h).
        try:
            if _insert_declare(
                    lines, f"DECLARE_REX_FUNC(sub_8242EAC8);  // {MARKER}"):
                changed = True
        except ValueError as e:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), f"{path}: {e}", None)
    mt_recover_here = [mt for mt in TARGETS_MT
                       if _mt_tag(mt) in found_mt and mt[9] == "RECOVER"]
    if mt_recover_here:
        # sub_82434368: declararla solo si falta en el fichero Y en su
        # header hermano (.106/.89 ya la tienen; las demas no).
        m = re.match(r"childoflight_recomp\.(\d+)\.cpp$",
                     path.replace("\\", "/").split("/")[-1])
        if m is None:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: no se pudo derivar el numero de fichero para "
                    "el header hermano",
                    None)
        import os
        hdr = os.path.join(os.path.dirname(path),
                           f"childoflight_funcs.{m.group(1)}.h")
        try:
            with open(hdr, encoding="utf-8",
                      errors="surrogateescape") as f:
                htext = f.read()
        except OSError:
            return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                    f"{path}: no se pudo leer el header hermano {hdr}",
                    None)
        decl_mt = f"DECLARE_REX_FUNC(sub_82434368);  // {MT_MARKER}"
        if ("DECLARE_REX_FUNC(sub_82434368)" not in htext
                and decl_mt not in "\n".join(lines)):
            try:
                if _insert_declare(lines, decl_mt):
                    changed = True
            except ValueError as e:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), f"{path}: {e}", None)
    # Ronda 24-fix (run #46 rojo): ninguna linea de guardia puede llevar
    # un backslash literal. El custom B2 de R24 se escribio con \\n/\\t
    # dobles y el bloque entero colapso en una sola linea fisica
    # (childoflight_recomp.63.cpp:9703 "expected expression"). Los
    # snippets de guardia nunca contienen backslashes, asi que cualquier
    # "\" en una linea GUARD_ es estado corrupto: fail-closed, sin
    # escribir el fichero.
    if changed:
        for _l in lines:
            if "GUARD_" in _l and "\\" in _l:
                return (set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(), set(),
                        f"{path}: linea de guardia con backslash literal "
                        f"(escape doble, colapsaria el bloque): {_l.strip()[:80]!r}",
                        None)
    new_text = eol.join(lines) if changed else None
    return (found_old, found_mt, found_r22, found_r23, found_r24, found_r25, found_r26, found_r27, found_r28, found_r30, found_r31, found_r32, found_r38, None, new_text)


def main():
    if len(sys.argv) < 2:
        print("usage: guard_r15_col.py [--dry-run] <glob>", file=sys.stderr)
        return 2
    dry_run = "--dry-run" in sys.argv
    # Ronda 16 (A2-R16-02): UN SOLO glob posicional. Antes,
    # `guard_r15_col.py a.cpp b.cpp` procesaba SOLO a.cpp en silencio
    # (next() tomaba el primer posicional e ignoraba el resto; solo se
    # delataba si un target vivia en el fichero ignorado, por el chequeo
    # de missing al final). Y con solo `--dry-run` (sin posicional),
    # next() tiraba StopIteration sin mensaje. Un solo glob es la unica
    # forma soportada: guard_r15_col.py "childoflight_recomp.*.cpp".
    positionals = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(positionals) != 1:
        print(f"guard_r15_col: ERROR: se esperaba exactamente un glob "
              f"posicional, recibidos {len(positionals)}: {positionals!r}",
              file=sys.stderr)
        return 2
    pattern = positionals[0]
    paths = sorted(glob.glob(pattern))
    if not paths:
        print(f"guard_r15_col: no files matched {pattern!r}", file=sys.stderr)
        return 1
    applied = []
    skipped = []
    found_old = set()
    found_mt = set()
    found_r22 = set()
    found_r23 = set()
    found_r24 = set()
    found_r25 = set()
    found_r26 = set()
    found_r27 = set()
    found_r28 = set()
    found_r30 = set()
    found_r31 = set()
    found_r32 = set()
    found_r38 = set()
    pending = []  # (path, new_text): written only after all files pass
    for path in paths:
        # Progreso por fichero (ronda 32, fix #55): el paso de CI murio
        # tras 10 minutos sin imprimir nada; la ultima linea impresa dice
        # donde se quedo. La FULL solo mira el exit code, no esta salida.
        print(f"guard_r15_col: checking {path}", flush=True)
        fo, fm, fr, fr23, fr24, fr25, fr26, fr27, fr28, fr30, fr31, fr32, fr38, error, new_text = guard_file(path, dry_run)
        if error:
            print(f"guard_r15_col: ERROR: {error}", file=sys.stderr)
            return 1
        found_old |= fo
        found_mt |= fm
        found_r22 |= fr
        found_r23 |= fr23
        found_r24 |= fr24
        found_r25 |= fr25
        found_r26 |= fr26
        found_r27 |= fr27
        found_r28 |= fr28
        found_r30 |= fr30
        found_r31 |= fr31
        found_r32 |= fr32
        found_r38 |= fr38
        if new_text is not None:
            pending.append((path, new_text))
        elif fo or fm or fr:
            skipped.append(path)
            print(f"guard_r15_col: already applied, skipped {path}")
    # Todos los targets deben estar presentes (guardados ahora o ya
    # aplicados): los 11 viejos, los 62 MT, los 57 R22, los 26 R23, los
    # 75 R24, los 58 R25, los 34 R26, los 28 R27, los 13 R28, los 16
    # R30, los 19 R31, los 46 R32 y los 6 R38.
    missing_old = sorted(set(TARGETS) - found_old)
    if missing_old:
        print(f"guard_r15_col: ERROR: old target(s) not guarded: "
              f"{', '.join(missing_old)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_mt = sorted(MT_IDS - found_mt)
    if missing_mt:
        print(f"guard_r15_col: ERROR: MT target(s) not guarded: "
              f"{', '.join(missing_mt)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_r22 = sorted(R22_IDS - found_r22)
    if missing_r22:
        print(f"guard_r15_col: ERROR: R22 target(s) not guarded: "
              f"{', '.join(missing_r22)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_r23 = sorted(R23_IDS - found_r23)
    if missing_r23:
        print(f"guard_r15_col: ERROR: R23 target(s) not guarded: "
              f"{', '.join(missing_r23)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_r24 = sorted(R24_IDS - found_r24)
    if missing_r24:
        print(f"guard_r15_col: ERROR: R24 target(s) not guarded: "
              f"{', '.join(missing_r24)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_r25 = sorted(R25_IDS - found_r25)
    if missing_r25:
        print(f"guard_r15_col: ERROR: R25 target(s) not guarded: "
              f"{', '.join(missing_r25)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_r26 = sorted(R26_IDS - found_r26)
    if missing_r26:
        print(f"guard_r15_col: ERROR: R26 target(s) not guarded: "
              f"{', '.join(missing_r26)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_r27 = sorted(R27_IDS - found_r27)
    if missing_r27:
        print(f"guard_r15_col: ERROR: R27 target(s) not guarded: "
              f"{', '.join(missing_r27)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_r28 = sorted(R28_IDS - found_r28)
    if missing_r28:
        print(f"guard_r15_col: ERROR: R28 target(s) not guarded: "
              f"{', '.join(missing_r28)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_r30 = sorted(R30_IDS - found_r30)
    if missing_r30:
        print(f"guard_r15_col: ERROR: R30 target(s) not guarded: "
              f"{', '.join(missing_r30)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_r31 = sorted(R31_IDS - found_r31)
    if missing_r31:
        print(f"guard_r15_col: ERROR: R31 target(s) not guarded: "
              f"{', '.join(missing_r31)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_r32 = sorted(R32_IDS - found_r32)
    if missing_r32:
        print(f"guard_r15_col: ERROR: R32 target(s) not guarded: "
              f"{', '.join(missing_r32)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    missing_r38 = sorted(R38_IDS - found_r38)
    if missing_r38:
        print(f"guard_r15_col: ERROR: R38 target(s) not guarded: "
              f"{', '.join(missing_r38)} -- the generated tree does not "
              "contain them (glob or codegen changed)", file=sys.stderr)
        return 1
    # (Ronda 17, A2-R17-04.) Write only now: every file transformed
    # cleanly and every target was found, so a failed run above modified
    # zero files. In dry-run mode nothing is written, same as before.
    for path, new_text in pending:
        if not dry_run:
            with open(path, "w", encoding="utf-8",
                      errors="surrogateescape", newline="") as f:
                f.write(new_text)
        applied.append(path)
        print(f"guard_r15_col: guarded {path}")
    print(f"guard_r15_col: OK -- {len(applied)} file(s) guarded, "
          f"{len(skipped)} already applied, old targets: "
          f"{len(found_old)}/{len(TARGETS)}, MT targets: "
          f"{len(found_mt)}/{len(MT_IDS)}, R22 targets: "
          f"{len(found_r22)}/{len(R22_IDS)}, R23 targets: "
          f"{len(found_r23)}/{len(R23_IDS)}, R24 targets: "
          f"{len(found_r24)}/{len(R24_IDS)}, R25 targets: "
          f"{len(found_r25)}/{len(R25_IDS)}, R26 targets: "
          f"{len(found_r26)}/{len(R26_IDS)}, R27 targets: "
          f"{len(found_r27)}/{len(R27_IDS)}, R28 targets: "
          f"{len(found_r28)}/{len(R28_IDS)}, R30 targets: "
          f"{len(found_r30)}/{len(R30_IDS)}, R31 targets: "
          f"{len(found_r31)}/{len(R31_IDS)}, R32 targets: "
          f"{len(found_r32)}/{len(R32_IDS)}, R38 targets: "
          f"{len(found_r38)}/{len(R38_IDS)}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
