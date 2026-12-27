#!/usr/bin/env python3
"""Post-codegen holder fix (run #82 crash family), with logging.

Runs on the GENERATED tree after tools/localize_fix_col.py, same CLI
(glob of childoflight_recomp.*.cpp). Fails loud if any anchor is missing:
a silently unpatched tree is exactly how run #82 shipped the crash.

Root cause (R36 report, verified in generated code):
  * The 60-byte sub-object at screen+156 is created only by the vtable
    init sub_82A61110 -> sub_824C4FD8 (Alloc(60, heap 66) + ctor
    sub_8242EAC8). sub_824C5150 (state-3 once-hook), sub_824C4B70
    (state 4) and sub_824C52F8 (state-2 once-hook, via sub_82488668)
    pass *(this+156) to sub_82459F10 with no null check; the
    game's own sibling sub_824C4C00 does check. Run #82 phone log:
    +156 == 0 at the state-3 hook -> lwz r11,4(r3) with r3 == 0.
  * Even when +156 exists, its holder *(obj+0) is never created: ctor
    gate A requires global 0x82D17754 != 0, it starts 0 (.bss tail)
    and no game code writes it. With the critsec flag 0x82CE9DF6 == 1,
    sub_82459F10 then does RtlEnterCriticalSection([holder+0]) with
    holder == 0 (R23 crash).

Fix (every site LOGS when it fires; no silent guards, no forced state):
  1. sub_8242EAC8: if gate-A global == 0, log once and jump straight to
     the Alloc(20) block (gate C) so the holder is created. r3 is NOT
     faked: it feeds sub_8242DE20 as `this` ([r3+68] list head). The
     list registration (gates A/B) is skipped because that list object
     does not exist. The skipped stw r30,80(r1) is re-executed in gate C.
  2. sub_824C5150 / sub_824C4B70 / sub_824C52F8: if +156 == 0, log
     (with counter) and create it exactly as the init would. If the
     Alloc fails, log, re-arm the once-flag (5150) / take the existing
     state!=4 path (4B70) / jump to the epilogue without SetState(2)
     (52F8), never crash, never force a sub-state. In 52F8 r5 (the
     previous vcall result) is a live argument of sub_82488668, so it
     is saved/restored around the Alloc+ctor recovery.
  3. sub_82459F10: if holder == 0, log once and skip Enter/Leave as a
     balanced pair (defense if Alloc(20) failed in gate C).

Telemetry (run #89, log only, no behavior change):
  4. sub_824C6A68 is the real SetState (r3 = this, r4 = new state,
     current state at this+152; sub_824C4D70 is the state-2 per-frame
     handler that calls it). Inserted right after the existing
     lwz r11,152(r3), it logs each transition (this, old -> new, caller
     LR, repeats of the previous episode) and a heartbeat every 300
     repeated SetState calls with the same this+state -- the R24
     failure mode was SetState(1) every frame with no log. It touches
     no guest register and no guest memory; transition logs are capped
     (first 200, then every 300th) so alternating objects cannot flood
     the log and slow the game.
"""
import glob
import os
import re
import sys

MARKER = "HOLDER_FIX_R82"

# Functions that receive a recovery block, and what those blocks call.
RECOVERY_FUNCS = ("sub_824C5150", "sub_824C4B70", "sub_824C52F8")
RECOVERY_CALLEES = ("sub_827AE488", "sub_8242EAC8")

CTOR = """\t// %s gate A: global 0x82D17754 nunca lo escribe el juego (vale 0
\t// siempre) y el ctor retornaba con holder 0. Salto directo al bloque
\t// Alloc(20) (gate C) para crear el holder; no se finge r3 (alimenta
\t// sub_8242DE20 como this). Log primera vez.
\tif (cr6.eq) {
\t\tstatic bool holder_fix_gateA_logged = false;
\t\tif (!holder_fix_gateA_logged) { holder_fix_gateA_logged = true; REXLOG_INFO("HOLDER_FIX_R82 gateA: global 0x82D17754==0, creando holder via gate C"); }
\t\tgoto loc_8242EAC8_holder_gateC;
\t}
""" % MARKER

RECOVERY_5150 = """\t// %s: +156 == 0 (init 82A61110 no corrio o Alloc fallo); crear
\t// como haria el init (Alloc 60 heap 66 + ctor 8242EAC8). Log con
\t// contador: si esto se dispara, el init no llego antes que el
\t// estado 3. Si el Alloc falla: log, rearmar once-flag +52 y saltar
\t// (reintenta el proximo frame; ningun sub-estado forzado).
\tif (ctx.r4.u32 == 0) {
\t\tstatic uint32_t holder_fix_5150_count = 0;
\t\tREXLOG_INFO("HOLDER_FIX_R82 5150: +156==0, creando sub-objeto (vez {})", ++holder_fix_5150_count);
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
\t\tREXLOG_INFO("HOLDER_FIX_R82 5150: Alloc(60) fallo, rearmando once-flag");
\t\tREX_STORE_U8(ctx.r31.u32 + 52, ctx.r3.u8);
\t\tgoto loc_824C5150_holder_skip;
\t}
\t// r3 volatil clobberado por Alloc/ctor: restaurar temporal r1+80.
\tctx.r3.s64 = ctx.r1.s64 + 80;
""" % MARKER

RECOVERY_4B70 = """\t// %s: +156 == 0 en estado 4; crear como haria el init. Log con
\t// contador. Si el Alloc falla, ruta existente estado != 4.
\tif (ctx.r3.u32 == 0) {
\t\tstatic uint32_t holder_fix_4b70_count = 0;
\t\tREXLOG_INFO("HOLDER_FIX_R82 4B70: +156==0, creando sub-objeto (vez {})", ++holder_fix_4b70_count);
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
\tif (ctx.r3.u32 == 0) {
\t\tREXLOG_INFO("HOLDER_FIX_R82 4B70: Alloc(60) fallo, ruta estado!=4");
\t\tgoto loc_824C4BE4;
\t}
""" % MARKER

RECOVERY_52F8 = """\t// %s: +156 == 0 en estado 2 (misma familia que 5150: 88668 pasa
\t// r4 como r3 a 59F10); crear como haria el init. Log con contador.
\t// r5 esta VIVO (resultado de la vcall anterior, argumento de
\t// 88668): guardar/restaurar alrededor de Alloc+ctor. r3 lo
\t// reescribe el addi r3,r1,80 siguiente; r29/r30 aun no se usan.
\t// Si Alloc/ctor devuelve 0: log y salto al epilogo sin SetState(2).
\tif (ctx.r4.u32 == 0) {
\t\tstatic uint32_t holder_fix_52f8_count = 0;
\t\tREXLOG_INFO("HOLDER_FIX_R82 52F8: +156==0, creando sub-objeto (vez {})", ++holder_fix_52f8_count);
\t\tuint64_t holder_fix_52f8_r5 = ctx.r5.u64;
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
\t\tctx.r5.u64 = holder_fix_52f8_r5;
\t\tif (ctx.r3.u32 == 0) {
\t\t\tREXLOG_INFO("HOLDER_FIX_R82 52F8: Alloc(60)/ctor devolvio 0, saltando al epilogo sin SetState(2)");
\t\t\tgoto loc_824C52F8_holder_skip;
\t\t}
\t}
""" % MARKER

HOLDER_ENTER = """\t// %s: holder nulo (Alloc(20) de gate C fallo); saltar Enter y
\t// Leave en pareja equilibrada. Log primera vez.
\tif (ctx.r29.u32 == 0) {
\t\tstatic bool holder_fix_enter_logged = false;
\t\tif (!holder_fix_enter_logged) { holder_fix_enter_logged = true; REXLOG_INFO("HOLDER_FIX_R82 59F10: holder==0, saltando Enter/Leave"); }
\t\tgoto loc_82459F48;
\t}
""" % MARKER

HOLDER_LEAVE = """\t// %s: holder nulo; el Enter no corrio, saltar Leave (equilibrado).
\tif (ctx.r29.u32 == 0) goto loc_82459F98;
""" % MARKER

STATE_MARKER = "STATE_R89"

STATE_TELEMETRY = """\t// %s telemetria (run #89): SetState real sub_824C6A68; r3=this,
\t// r4=estado nuevo, r11=estado actual (this+152, ya cargado arriba).
\t// Solo log: no toca registros ni memoria guest. Transicion siempre
\t// (tope: primeras 200 y luego cada 300, anti-inundacion); repeticion
\t// del mismo this+estado cada 300 llamadas (modo de fallo R24:
\t// SetState(1) cada frame sin log).
\t{
\t\tstatic uint32_t state_r89_last_this = 0;
\t\tstatic int32_t state_r89_last_new = -1;
\t\tstatic uint32_t state_r89_repeats = 0;
\t\tstatic uint32_t state_r89_total = 0;
\t\tstatic uint32_t state_r89_transitions = 0;
\t\t++state_r89_total;
\t\tif (ctx.r3.u32 == state_r89_last_this && ctx.r4.s32 == state_r89_last_new) {
\t\t\t++state_r89_repeats;
\t\t\tif (state_r89_repeats %% 300 == 0) {
\t\t\t\tREXLOG_INFO("STATE repeat this={:08X} state={} repeats={} total={} lr={:08X}", ctx.r3.u32, ctx.r4.s32, state_r89_repeats, state_r89_total, static_cast<uint32_t>(ctx.lr));
\t\t\t}
\t\t} else {
\t\t\t++state_r89_transitions;
\t\t\tif (state_r89_transitions <= 200 || state_r89_transitions %% 300 == 0) {
\t\t\t\tREXLOG_INFO("STATE this={:08X} old={} new={} repeats_prev={} total={} lr={:08X}", ctx.r3.u32, r11.s32, ctx.r4.s32, state_r89_repeats, state_r89_total, static_cast<uint32_t>(ctx.lr));
\t\t\t}
\t\t\tstate_r89_last_this = ctx.r3.u32;
\t\t\tstate_r89_last_new = ctx.r4.s32;
\t\t\tstate_r89_repeats = 0;
\t\t}
\t}
""" % STATE_MARKER


def func_span(text, name):
    start = text.find("DEFINE_REX_FUNC(%s)" % name)
    if start < 0:
        return None
    end = text.find("\n}\n", start)
    if end < 0:
        return None
    return start, end + 3


def patch_func(text, name, edits, marker=MARKER):
    """edits: list of (anchor, insert_after_anchor_or_None, insert_before)."""
    span = func_span(text, name)
    if span is None:
        raise SystemExit("patch_holder: %s not found" % name)
    start, end = span
    body = text[start:end]
    if marker in body:
        return text, 0
    for anchor, after, before in edits:
        if body.count(anchor) != 1:
            raise SystemExit(
                "patch_holder: anchor x%d in %s: %r" % (body.count(anchor), name, anchor[:70]))
        if after is not None:
            body = body.replace(anchor, anchor + after, 1)
        if before is not None:
            body = body.replace(anchor, before + anchor, 1)
    return text[:start] + body + text[end:], len(edits)


def ensure_decls(text, path):
    """Declare RECOVERY_CALLEES before use in a TU that has recovery blocks.

    Each TU includes only its own shard header, which need not declare the
    functions the recovery blocks call (run #83: undeclared sub_8242EAC8).
    Independent of the per-function MARKER check, so a tree patched by the
    older script gets its missing declarations too. Returns (text, added).
    """
    first_def = re.search(r"^DEFINE_REX_FUNC\(", text, re.M)
    if first_def is None:
        raise SystemExit("patch_holder: no DEFINE_REX_FUNC in %s" % path)
    includes = list(re.finditer(r'^#include[ \t]+[<"]([^>"\n]+)[>"][^\n]*\n',
                                text[:first_def.start()], re.M))
    if not includes:
        raise SystemExit("patch_holder: no #include before code in %s" % path)
    shards = [m for m in includes if re.search(r"_funcs(\.\d+)?\.h$", m.group(1))]
    at = (shards or includes)[-1].end()
    header = ""
    if shards:
        hpath = os.path.join(os.path.dirname(path), shards[-1].group(1))
        if os.path.isfile(hpath):
            with open(hpath, encoding="utf-8", errors="surrogateescape") as f:
                header = f.read()
    missing = []
    for callee in RECOVERY_CALLEES:
        uses = []
        for name in RECOVERY_FUNCS:
            span = func_span(text, name)
            if span is not None:
                pos = text.find("%s(ctx, base);" % callee, span[0], span[1])
                if pos >= 0:
                    uses.append(pos)
        if not uses:
            continue
        decl = re.compile(r"^[ \t]*(?:DECLARE|DEFINE)_REX_FUNC\(%s\)" % callee, re.M)
        if decl.search(header) or decl.search(text, 0, min(uses)):
            continue
        missing.append(callee)
    if not missing:
        return text, 0
    block = "// %s: el shard no declara lo que llaman los bloques recovery.\n" % MARKER
    block += "".join("DECLARE_REX_FUNC(%s);\n" % c for c in missing)
    print("patch_holder: %s declares %s" % (path, ", ".join(missing)))
    return text[:at] + block + text[at:], len(missing)


def main():
    files = []
    for pat in sys.argv[1:]:
        files.extend(sorted(glob.glob(pat)))
    if not files:
        raise SystemExit("patch_holder: no files matched")
    total = 0
    func_edits = 0
    seen = set()
    for path in files:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            text = f.read()
        orig = text
        if "DEFINE_REX_FUNC(sub_8242EAC8)" in text:
            seen.add("sub_8242EAC8")
            text, n = patch_func(text, "sub_8242EAC8", [
                ("\t// lwz r3,30548(r11)\n\tctx.r3.u64 = REX_LOAD_U32(r11.u32 + 30548);\n\t// cmplwi cr6,r3,0\n\tcr6.compare<uint32_t>(ctx.r3.u32, 0, ctx.xer);\n",
                 CTOR, None),
                ("\t// li r11,1\n\tr11.s64 = 1;\n\t// lis r6,16576\n",
                 None, "loc_8242EAC8_holder_gateC:\n"),
            ])
            total += n
            func_edits += n
        if "DEFINE_REX_FUNC(sub_824C5150)" in text:
            seen.add("sub_824C5150")
            text, n = patch_func(text, "sub_824C5150", [
                ("\t// lwz r4,156(r31)\n\tctx.r4.u64 = REX_LOAD_U32(ctx.r31.u32 + 156);\n",
                 RECOVERY_5150, None),
                ("\t// addi r1,r1,128\n\tctx.r1.s64 = ctx.r1.s64 + 128;\n",
                 None, "loc_824C5150_holder_skip:\n"),
            ])
            total += n
            func_edits += n
        if "DEFINE_REX_FUNC(sub_824C4B70)" in text:
            seen.add("sub_824C4B70")
            text, n = patch_func(text, "sub_824C4B70", [
                ("\t// lwz r3,156(r3)\n\tctx.r3.u64 = REX_LOAD_U32(ctx.r3.u32 + 156);\n",
                 RECOVERY_4B70, None),
            ])
            total += n
            func_edits += n
        if "DEFINE_REX_FUNC(sub_824C52F8)" in text:
            seen.add("sub_824C52F8")
            text, n = patch_func(text, "sub_824C52F8", [
                ("\t// lwz r4,156(r31)\n\tctx.r4.u64 = REX_LOAD_U32(ctx.r31.u32 + 156);\n",
                 RECOVERY_52F8, None),
                ("\t// addi r1,r1,160\n\tctx.r1.s64 = ctx.r1.s64 + 160;\n",
                 None, "loc_824C52F8_holder_skip:\n"),
            ])
            total += n
            func_edits += n
        if "DEFINE_REX_FUNC(sub_82459F10)" in text:
            seen.add("sub_82459F10")
            # Enter and Leave share the lwz r3,0(r29) anchor text; patch
            # by position: first occurrence gets ENTER, second LEAVE.
            span = func_span(text, "sub_82459F10")
            start, end = span
            body = text[start:end]
            if MARKER not in body:
                anchor = "\t// lwz r3,0(r29)\n\tctx.r3.u64 = REX_LOAD_U32(ctx.r29.u32 + 0);\n"
                if body.count(anchor) != 2:
                    raise SystemExit("patch_holder: 59F10 anchor x%d" % body.count(anchor))
                # Positional insert: a second replace() would re-find the
                # first anchor (ENTER keeps it) and stack both guards
                # before Enter, leaving Leave unguarded (run #83 review).
                first, second = body.find(anchor), body.rfind(anchor)
                body = (body[:first] + HOLDER_ENTER + body[first:second]
                        + HOLDER_LEAVE + body[second:])
                text = text[:start] + body + text[end:]
                total += 2
                func_edits += 2
        if "DEFINE_REX_FUNC(sub_824C6A68)" in text:
            seen.add("sub_824C6A68")
            text, n = patch_func(text, "sub_824C6A68", [
                ("\t// lwz r11,152(r3)\n\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 152);\n"
                 "\t// mr r31,r3\n\tctx.r31.u64 = ctx.r3.u64;\n",
                 STATE_TELEMETRY, None),
            ], marker=STATE_MARKER)
            total += n
            func_edits += n
        if any("DEFINE_REX_FUNC(%s)" % name in text for name in RECOVERY_FUNCS):
            text, n = ensure_decls(text, path)
            total += n
        if text != orig:
            with open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
                f.write(text)
            print("patch_holder: %s patched" % path)
    expected = {"sub_8242EAC8", "sub_824C5150", "sub_824C4B70",
                "sub_824C52F8", "sub_82459F10", "sub_824C6A68"}
    if seen != expected:
        raise SystemExit("patch_holder: missing functions %s (seen %s)"
                         % (sorted(expected - seen), sorted(seen)))
    # 10 = pristine tree (9 holder + 1 STATE); 1 = holder-patched tree
    # gaining only STATE; 9 = STATE-patched tree gaining only holder;
    # 0 = fully patched, only declarations may be added.
    if total == 0 or func_edits not in (0, 1, 9, 10):
        raise SystemExit("patch_holder: %d edits (%d de funcion), expected "
                         "10/9/1 de funcion o solo declaraciones sobre arbol "
                         "ya parcheado" % (total, func_edits))
    print("patch_holder: %d edits, marker %s + %s" % (total, MARKER, STATE_MARKER))


if __name__ == "__main__":
    main()
