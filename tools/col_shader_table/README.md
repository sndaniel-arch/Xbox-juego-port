# Embedded known-shader table (T1) — generator

Generates `tools/rexauto/android/sdk/rexglue-sdk/src/graphics/vulkan/col_shader_table_data.cpp`,
the table of Child of Light shaders compiled into `librexgpu-xenos.so` and
preloaded at startup by `VulkanPipelineCache::PreloadEmbeddedShaderTable()`.

The table is the same *idea* as ALMR-Liddell's `g_shaderCacheEntries`
(hash of the guest shader → host bytes), re-implemented from scratch for
our pipeline cache. No code is copied from ALMR-Liddell or any other port.

## What the table holds per entry

`(ucode_data_hash u64, modification u64)` → SPIR-V blob + resource bindings.

- The key is the pair: one guest shader has several translations, one per
  `SpirvShaderTranslator::Modification` value (`kVersion` 12 at generation).
- The SPIR-V alone is not enough: the Vulkan command processor picks
  pipeline layouts and uploads textures from the shader's texture/sampler
  binding lists. An entry therefore also carries those lists when they were
  captured at dump time (`bindings_known == 1`). Without them, an entry is
  only installable when the shader provably fetches no textures.

## How to complete the census (blocked until JUGAR works)

Today only the title screen is censused (17 shaders, A1-R29): the game
crashes with SIGSEGV when JUGAR is pressed, so no log ever reaches the
first level. The shipped table is therefore a **skeleton**: 17 census-only
entries (hash known, no SPIR-V, no bindings). It proves the format, the
generator, the lookup and the preload path; it speeds up nothing yet.

When JUGAR works, complete the census like this:

1. Launch with the shader dump enabled:
   `dump_shaders=<directory>` (cvar; the translator dumps
   `shader_{HASH16}_{MOD16}.{prefix}.bin.{vert,frag}` per translated
   shader — see A1-R29 §2.6). Play the title screen **and** the first
   level; then keep playing: every new shader the game uses lands in
   that directory.
   - NOTE (A1-R29 §2.6): the Vulkan backend has no dump call wired today
     (only D3D12 calls `Translation::Dump`). Wiring the Vulkan dump call
     is a separate, small job for the round that runs the dump — it is
     NOT part of R29.
2. Capture the bindings sidecar per shader
   (`shader_{HASH16}_{MOD16}.bindings.txt`): the dump writes only the
   SPIR-V. The bindings must be captured from the live translated shader
   (`SpirvShader::GetTextureBindingsAfterTranslation()`,
   `GetSamplerBindingsAfterTranslation()`,
   `GetUsedTextureMaskAfterTranslation()`). The writer for this sidecar
   is also part of the dump-round job; the format it must write is:
   ```
   # one line per binding; numbers decimal or 0x-hex
   tex <fetch_constant> <dimension> <is_signed>      # dimension: xenos::FetchOpDimension (0..3)
   sam <fetch_constant> <mag> <min> <mip> <aniso>    # filters: xenos::TextureFilter / AnisoFilter
   mask <used_texture_mask>                          # hex, e.g. 0x00000005
   ```
   Without the sidecar, textured shaders fall back to normal translation
   (correct, just slower) — the table still helps fetch-free shaders.
3. Copy the dump directory here as `dump/` (not checked in until it
   exists) and regenerate:
   ```
   python3 tools/col_shader_table/generate_col_shader_table.py \
       --dump-dir tools/col_shader_table/dump \
       --census <censo-hashes-titulo.txt> \
       --out tools/rexauto/android/sdk/rexglue-sdk/src/graphics/vulkan/col_shader_table_data.cpp
   ```
   `--census` keeps the title hashes that the dump did not cover as
   census-only entries. Re-running with a bigger dump only grows the table;
   entries are sorted and the output is deterministic.
4. Check the generated file in. It is the file the build compiles; the
   generator is the tool that produces it, not a build-time download.

## Build step (for A4 to wire)

The table is a checked-in generated file, so the build needs no dump at
build time. The CI step to add (A4; do NOT edit `buddy.yml` in R29) is a
drift check in the recompile workflow, after checkout:

```yaml
- name: Check embedded shader table is up to date
  run: |
    python3 tools/col_shader_table/generate_col_shader_table.py \
      --dump-dir tools/col_shader_table/dump \
      --census tools/col_shader_table/censo-hashes-titulo.txt \
      --out /tmp/col_shader_table_data.cpp
    cmp /tmp/col_shader_table_data.cpp \
      tools/rexauto/android/sdk/rexglue-sdk/src/graphics/vulkan/col_shader_table_data.cpp
```

The step needs the dump directory and the census file checked in next to
the generator. The census lives in the round's work directory today; A4
moves a copy here when the dump exists. Until the dump exists, the step
runs in census-only mode (`--census` without `--dump-dir`) and the
checked-in skeleton must match it. If the translator changes
(`Modification::kVersion` bump), regenerate with the new version: the
preload refuses a table built for another version, so a stale table can
never silently install wrong SPIR-V.

## Startup cost and waves

Measured on the phone (A1-R29 §2.4): creating the 15 title pipelines took
a 9 ms median / 163 ms max / 616 ms serial sum; preloading 5 stored
pipelines took 14 ms. The title table (17 shaders) preloads in well
under 1 s. The preload has a 2 s budget (`kEmbeddedShaderPreloadBudgetMs`
in `pipeline_cache.cpp`): if the table ever grows past it, installing
stops and the lazy path in `EnsureShadersTranslated()` installs the rest
on first use. Waves, when the full-game dump exists:

- Wave 0 (this round): title only, 17 census-only entries.
- Wave 1: title + first level, from the first dump run.
- Wave 2: full game, from a complete playthrough. If the full table ever
  makes startup measurably slower on Mali, the budget + lazy path already
  bound it; splitting the table by area would be the next step, not a
  redesign.
