#!/usr/bin/env python3
"""ARMv8-A baseline gate over llvm-objdump -d output.

Fails on any post-ARMv8-A instruction, with one proven exception:
the compiler-rt outline-atomics helpers (__aarch64_cas*, __aarch64_ldadd*,
__aarch64_swp*, ...) that clang/NDK emits into every arm64 .so. Those
helpers check the LSE hwcap at runtime (init_have_lse_atomics) and fall
back to ldaxr/stlxr loops, so the LSE instruction inside them never runs
on an ARMv8.0 CPU. Run #78 proved the old plain grep flagged exactly
that in the stock NDK libc++_shared.so (7 guarded LSE instructions).

Only the mnemonic field is matched (anchored, suffix whitelist), so
symbol names like swprintf no longer false-match the swp family.
Non-LSE post-v8 instructions fail even inside __aarch64_* helpers.

Run #79: the packaged libc++_shared.so is stripped, so llvm-objdump
attributes the local outline-atomics helpers to the nearest dynamic
symbol (__emutls_get_address) and the label check alone false-fails.
Verified on stock NDK 27.2 libc++_shared.so, stripped locally to
reproduce run #79 exactly: every LSE instruction sits in a helper
guarded by adrp x16 / ldrb w16, [x16, #flag] / cbz w16, +8 skipping
LSE+ret into an ldaxr/stlxr fallback; init_have_lse_atomics sets that
flag from getauxval(AT_HWCAP) bit 8 (HWCAP_ATOMICS). So an LSE insn
is also allowed when that exact guard pattern immediately precedes
it, whatever the (possibly stripped) label says. Unguarded LSE in
own code still fails.
"""
import re
import sys

LSE = re.compile(
    r"^(?:ldadd|stadd|ldclr|stclr|ldset|stset|ldeor|steor|ldsmax|stsmax|"
    r"ldsmin|stsmin|ldumax|stumax|ldumin|stumin|swp|cas|casp)"
    r"(?:a|l|al)?[bh]?$"
)
POST_V8 = re.compile(
    r"^(?:"
    r"ldapr[bh]?|stllr[bh]?|"
    r"crc32c?[bhwx]|"
    r"aes[de]|aesimc|aesmc|"
    r"sha1[cmph]|sha1su[01]|sha256h2?|sha256su[01]|"
    r"sha512h2?|sha512su[01]|pmull2?|"
    r"[us]dot|usdot|smmla|ummla|usmmla|bfdot|bfmmla|bfcvt|"
    r"fjcvtzs|rdvl|addvl"
    r")$"
)
LABEL = re.compile(r"^[0-9a-f]+ <([^>]+)>:")
INSN = re.compile(r"^\s+([0-9a-f]+):\s+[0-9a-f]{8}\s+(\S+)\s*(.*)$")
GUARD_LDRB = re.compile(r"^w16, \[x16, #0x[0-9a-f]+\]$")
GUARD_CBZ = re.compile(r"^w16, 0x([0-9a-f]+)(?:\s|$)")


def guarded(prev, addr):
    """Exact compiler-rt outline-atomics guard immediately before addr:
    adrp x16, ... / ldrb w16, [x16, #flag] / cbz w16, addr+8
    (skips the LSE insn and its ret, into the ldaxr/stlxr fallback)."""
    if len(prev) < 3:
        return False
    (a1, m1, o1), (a2, m2, o2), (a3, m3, o3) = prev[-3:]
    if not (a1 + 4 == a2 and a2 + 4 == a3 and a3 + 4 == addr):
        return False
    if m1 != "adrp" or not o1.startswith("x16,"):
        return False
    if m2 != "ldrb" or not GUARD_LDRB.match(o2):
        return False
    m = GUARD_CBZ.match(o3)
    return m3 == "cbz" and m is not None and int(m.group(1), 16) == addr + 8


def check(path):
    fn = ""
    bad = []
    prev = []
    with open(path, errors="replace") as f:
        for line in f:
            m = LABEL.match(line)
            if m:
                fn = m.group(1)
                continue
            m = INSN.match(line)
            if not m:
                continue
            addr = int(m.group(1), 16)
            mn = m.group(2)
            if LSE.match(mn):
                # Guarded outline-atomics helper: safe on ARMv8.0.
                # Label proves it unstripped; the guard pattern proves
                # it stripped (run #79, __emutls_get_address label).
                if fn.startswith("__aarch64_") or guarded(prev, addr):
                    pass
                else:
                    bad.append((fn, mn, line.strip()))
            elif POST_V8.match(mn):
                bad.append((fn, mn, line.strip()))
            prev.append((addr, mn, m.group(3).strip()))
            del prev[:-3]
    return bad


def main():
    if len(sys.argv) != 3:
        print("usage: ci_check_armv8.py <objdump.txt> <so-name>")
        return 2
    bad = check(sys.argv[1])
    if bad:
        for fn, mn, line in bad[:10]:
            print(f"::error::{sys.argv[2]} has post-armv8-a instruction "
                  f"{mn} in {fn}: {line}")
        return 1
    print(f"{sys.argv[2]}: armv8-a baseline OK "
          f"(guarded outline-atomics helpers allowed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
