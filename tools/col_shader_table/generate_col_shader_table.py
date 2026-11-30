#!/usr/bin/env python3
"""Generate the embedded known-shader table (Ronda 29, T1).

Reads a shader dump captured by playing Child of Light and emits the C++
file compiled into librexgpu-xenos.so
(tools/rexauto/android/sdk/rexglue-sdk/src/graphics/vulkan/col_shader_table_data.cpp).

Inputs
------
--dump-dir DIR
    Directory with the files produced by the dump run (see
    tools/col_shader_table/README.md):
      shader_{HASH16}_{MOD16}.{prefix}.bin.{vert,frag}
          SPIR-V as written by Shader::Translation::Dump (translated_binary_,
          SPIR-V 1.5 from our own translator). HASH is the XXH3-64 of the
          guest ucode, MOD is the SpirvShaderTranslator::Modification value.
      shader_{HASH16}_{MOD16}.bindings.txt   (optional, per shader)
          Resource bindings captured from the live translated shader, one
          line each (see README.md for the format):
              tex <fetch_constant> <dimension> <is_signed>
              sam <fetch_constant> <mag> <min> <mip> <aniso>
              mask <used_texture_mask hex>
          Without this file the entry is emitted with bindings_known = 0
          (installable only if the shader fetches no textures).
--census FILE   (optional, skeleton mode)
    The A1 title-screen census (work-a1/censo-hashes-titulo.txt): hashes
    whose SPIR-V has not been dumped yet are emitted as census-only entries
    (spirv_word_count = 0, bindings_known = 0). Dump entries win over census
    entries for the same hash. The title skeleton shipped in R29 was made
    with:  --census <censo-hashes-titulo.txt>  and no --dump-dir.
--modification-version N   (default 12 = Modification::kVersion)
    Written into the table; the preload refuses a table built for a
    different translator version.
--out FILE
    Generated .cpp to write. Output is deterministic (sorted entries, no
    timestamps) so CI can fail on drift between the checked-in file and a
    regeneration.

Exit status: 0 on success, 2 on any invalid input (bad SPIR-V magic, bad
filename, bad bindings line, duplicate (hash, modification) with different
content). Nothing is written on failure.

This script contains no code from ALMR-Liddell or any other port.
"""

import argparse
import re
import sys
from pathlib import Path

SPIRV_MAGIC = bytes((0x03, 0x02, 0x23, 0x07))
DUMP_RE = re.compile(
    r"^shader_([0-9A-Fa-f]{16})_([0-9A-Fa-f]{16})\..+\.bin\.(vert|frag)$")
BINDINGS_RE = re.compile(r"^shader_([0-9A-Fa-f]{16})_([0-9A-Fa-f]{16})\.bindings\.txt$")
SHADER_TYPE_VERTEX = 0
SHADER_TYPE_PIXEL = 1


class GenerateError(Exception):
    pass


def parse_bindings(path, key):
    """Parse one shader_{hash}_{mod}.bindings.txt sidecar."""
    tex = []
    sam = []
    mask = 0
    seen_mask = False
    for lineno, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        try:
            if parts[0] == "tex" and len(parts) == 4:
                fc, dim, signed_ = (int(p, 0) for p in parts[1:])
                if not 0 <= fc < 32 or not 0 <= dim <= 3 or signed_ not in (0, 1):
                    raise ValueError("out of range")
                tex.append((fc, dim, signed_))
            elif parts[0] == "sam" and len(parts) == 6:
                fc, mag, mn, mip, aniso = (int(p, 0) for p in parts[1:])
                if not 0 <= fc < 32 or not all(0 <= v <= 3 for v in (mag, mn, mip)) \
                        or not 0 <= aniso <= 7:
                    raise ValueError("out of range")
                sam.append((fc, mag, mn, mip, aniso))
            elif parts[0] == "mask" and len(parts) == 2:
                if seen_mask:
                    raise ValueError("duplicate mask")
                mask = int(parts[1], 0)
                if not 0 <= mask < 2 ** 32:
                    raise ValueError("out of range")
                seen_mask = True
            else:
                raise ValueError("unknown line")
        except ValueError as exc:
            raise GenerateError(
                f"{path.name}:{lineno}: invalid bindings line {line!r} ({exc})")
    return tex, sam, mask


def read_dump_dir(dump_dir):
    """Return {(hash, mod): entry-dict} from a dump directory."""
    entries = {}
    bindings_files = {}
    for path in sorted(dump_dir.iterdir()):
        m = BINDINGS_RE.match(path.name)
        if m and path.is_file():
            bindings_files[(int(m.group(1), 16), int(m.group(2), 16))] = path
    for path in sorted(dump_dir.iterdir()):
        m = DUMP_RE.match(path.name)
        if not m or not path.is_file():
            continue
        key = (int(m.group(1), 16), int(m.group(2), 16))
        shader_type = SHADER_TYPE_VERTEX if m.group(3) == "vert" else SHADER_TYPE_PIXEL
        data = path.read_bytes()
        if len(data) < 20 or len(data) % 4 != 0 or data[:4] != SPIRV_MAGIC:
            raise GenerateError(
                f"{path.name}: not a SPIR-V module (want magic 03 02 23 07, "
                f"size % 4 == 0, size >= 20; got {len(data)} bytes)")
        words = [int.from_bytes(data[i:i + 4], "little")
                 for i in range(0, len(data), 4)]
        if key in entries:
            prev = entries[key]
            if prev["shader_type"] != shader_type or prev["words"] != words:
                raise GenerateError(
                    f"{path.name}: duplicate (hash, modification) with different content")
            continue
        tex, sam, mask = [], [], 0
        bindings_known = False
        if key in bindings_files:
            tex, sam, mask = parse_bindings(bindings_files[key], key)
            bindings_known = True
        entries[key] = {
            "hash": key[0], "mod": key[1], "shader_type": shader_type,
            "words": words, "tex": tex, "sam": sam, "mask": mask,
            "bindings_known": bindings_known,
        }
    for key in bindings_files:
        if key not in entries:
            raise GenerateError(
                f"shader_{key[0]:016X}_{key[1]:016X}.bindings.txt has no matching .bin dump")
    return entries


def read_census(census_path):
    """Return {hash: shader_type} from the A1 census file."""
    hashes = {}
    section = None
    for raw in census_path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section == "vertex_shaders":
            hashes[int(line, 16)] = SHADER_TYPE_VERTEX
        elif section == "pixel_shaders":
            hashes[int(line, 16)] = SHADER_TYPE_PIXEL
    return hashes


def c_words(name, words):
    out = [f"static const uint32_t {name}[] = {{"]
    for i in range(0, len(words), 4):
        out.append("    " + " ".join(f"0x{w:08X}u," for w in words[i:i + 4]))
    out.append("};")
    return "\n".join(out)


def generate(entries, modification_version, source_note):
    """Render the generated .cpp for sorted entries (list of dicts)."""
    lines = []
    lines.append("// GENERATED FILE - DO NOT EDIT BY HAND.")
    lines.append("// Generated by tools/col_shader_table/generate_col_shader_table.py")
    lines.append(f"//   {source_note}")
    lines.append("// Ronda 29 (T1): embedded known-shader table for Child of Light.")
    lines.append("// Entries with spirv_word_count == 0 are census-only: the hash is")
    lines.append("// known from the title-screen census but the SPIR-V has not been")
    lines.append("// dumped yet (dump requires playing past the title screen).")
    lines.append("// modification_version is SpirvShaderTranslator::Modification::kVersion")
    lines.append("// at generation time; the preload refuses a table built for another")
    lines.append("// version.")
    lines.append("#include <rex/graphics/vulkan/col_shader_table.h>")
    lines.append("")
    lines.append("namespace rex::graphics::vulkan {")
    lines.append("")
    # Deduplicate identical binding sets (bindings do not depend on the
    # modification, so several entries of one shader share one array).
    tex_arrays = {}
    sam_arrays = {}

    def array_name(kind, bindings, prefix):
        table = tex_arrays if kind == "tex" else sam_arrays
        if bindings in table:
            return table[bindings]
        name = f"kColBindings{prefix}_{len(table)}"
        table[bindings] = name
        return name

    blob_defs = []
    for e in entries:
        if e["words"]:
            blob_defs.append(c_words(
                f"kColSpirv_{e['hash']:016X}_{e['mod']:016X}", e["words"]))
    # Assign binding array names in entry order for determinism.
    entry_tex_names = []
    entry_sam_names = []
    for e in entries:
        if e["bindings_known"] and e["tex"]:
            entry_tex_names.append(array_name("tex", tuple(e["tex"]), "Tex"))
        else:
            entry_tex_names.append(None)
        if e["bindings_known"] and e["sam"]:
            entry_sam_names.append(array_name("sam", tuple(e["sam"]), "Sam"))
        else:
            entry_sam_names.append(None)
    inner = []
    for bindings, name in sorted(tex_arrays.items(), key=lambda kv: kv[1]):
        fields = ",\n".join(
            "    {%du, %du, %du}" % b for b in bindings)
        inner.append(
            f"const ColShaderTableTextureBinding {name}[] = {{\n{fields}\n}};")
    for bindings, name in sorted(sam_arrays.items(), key=lambda kv: kv[1]):
        fields = ",\n".join(
            "    {%du, %du, %du, %du, %du}" % b for b in bindings)
        inner.append(
            f"const ColShaderTableSamplerBinding {name}[] = {{\n{fields}\n}};")
    inner.extend(blob_defs)
    if inner:
        lines.append("namespace {")
        lines.append("")
        lines.extend(inner)
        lines.append("")
        lines.append("}  // namespace")
        lines.append("")
    type_name = {SHADER_TYPE_VERTEX: "vertex", SHADER_TYPE_PIXEL: "pixel"}
    lines.append("const ColShaderTableEntry kColEmbeddedShaderTableEntries[] = {")
    for e, tex_name, sam_name in zip(entries, entry_tex_names, entry_sam_names):
        h, mod = e["hash"], e["mod"]
        if e["words"]:
            blob = f"kColSpirv_{h:016X}_{mod:016X}"
            count = str(len(e["words"]))
        else:
            blob, count = "nullptr", "0"
        tex_ptr = tex_name if tex_name else "nullptr"
        sam_ptr = sam_name if sam_name else "nullptr"
        known = "1" if e["bindings_known"] else "0"
        comment = f"// {type_name[e['shader_type']]}"
        if not e["words"]:
            comment += " (census-only, no SPIR-V yet)"
        if e["bindings_known"] and not e["tex"] and not e["sam"]:
            comment += " (bindings known: none)"
        lines.append(
            f"    {{0x{h:016X}uLL, 0x{mod:016X}uLL, {e['shader_type']}u, "
            f"{count}u, {blob}, {tex_ptr}, {len(e['tex'])}u, {sam_ptr}, "
            f"{len(e['sam'])}u, 0x{e['mask']:08X}u, {known}u}}, {comment}")
    lines.append("};")
    lines.append("")
    lines.append("const ColShaderTable kColEmbeddedShaderTable = {")
    lines.append("    kColShaderTableMagic,")
    lines.append("    kColShaderTableFormatVersion,")
    lines.append(f"    {modification_version}u,  // Modification::kVersion at generation")
    lines.append(f"    {len(entries)}u,")
    lines.append("    kColEmbeddedShaderTableEntries,")
    lines.append("};")
    lines.append("")
    lines.append("}  // namespace rex::graphics::vulkan")
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dump-dir", type=Path)
    parser.add_argument("--census", type=Path)
    parser.add_argument("--modification-version", type=int, default=12)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.dump_dir is None and args.census is None:
        parser.error("need --dump-dir and/or --census")
    try:
        entries = {}
        notes = []
        if args.dump_dir is not None:
            if not args.dump_dir.is_dir():
                raise GenerateError(f"dump dir not found: {args.dump_dir}")
            entries = read_dump_dir(args.dump_dir)
            notes.append(f"--dump-dir {args.dump_dir.name} ({len(entries)} dumped shaders)")
        if args.census is not None:
            census = read_census(args.census)
            added = 0
            for h, shader_type in census.items():
                if any(e["hash"] == h for e in entries.values()):
                    continue
                entries[(h, 0)] = {
                    "hash": h, "mod": 0, "shader_type": shader_type,
                    "words": [], "tex": [], "sam": [], "mask": 0,
                    "bindings_known": False,
                }
                added += 1
            notes.append(f"--census {args.census.name} ({added} census-only entries)")
        ordered = [entries[k] for k in sorted(entries)]
        text = generate(ordered, args.modification_version, " ".join(notes))
    except GenerateError as exc:
        print(f"generate_col_shader_table: error: {exc}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    with_spirv = sum(1 for e in ordered if e["words"])
    with_bindings = sum(1 for e in ordered if e["bindings_known"])
    print(f"wrote {args.out}: {len(ordered)} entries "
          f"({with_spirv} with SPIR-V, {with_bindings} with bindings, "
          f"{len(ordered) - with_spirv} census-only)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
