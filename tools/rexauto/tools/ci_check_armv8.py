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
INSN = re.compile(r"^\s+[0-9a-f]+:\s+[0-9a-f]{8}\s+(\S+)")


def check(path):
    fn = ""
    bad = []
    with open(path, errors="replace") as f:
        for line in f:
            m = LABEL.match(line)
            if m:
                fn = m.group(1)
                continue
            m = INSN.match(line)
            if not m:
                continue
            mn = m.group(1)
            if LSE.match(mn):
                # Guarded outline-atomics helper: safe on ARMv8.0.
                if fn.startswith("__aarch64_"):
                    continue
                bad.append((fn, mn, line.strip()))
            elif POST_V8.match(mn):
                bad.append((fn, mn, line.strip()))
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
