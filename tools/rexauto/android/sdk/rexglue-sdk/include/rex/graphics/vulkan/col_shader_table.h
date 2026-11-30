#pragma once
/**
 * Ronda 29, T1 (ALMR-Liddell technique, own code only): embedded known-shader
 * table for Child of Light.
 *
 * What this is: a census of the game's guest shaders, captured by playing it
 * (see tools/col_shader_table/README.md), stored as SPIR-V translated by our
 * own translator, compiled into librexgpu-xenos.so, and preloaded at startup
 * by VulkanPipelineCache::PreloadEmbeddedShaderTable() instead of being
 * translated on first use in the middle of a frame. It is the same idea as
 * ALMR's g_shaderCacheEntries table (hash of the guest shader -> host bytes),
 * re-implemented from scratch for our pipeline cache; no code is copied from
 * ALMR-Liddell or any other port.
 *
 * Dependency-free by design: only <cstdint>/<cstddef>, no rex headers, so
 * the table can be unit-tested with a plain host compiler (see
 * hunt-v146-round29-fixes/work-a2/harness_col_shader_table.cpp) and the
 * generator script can emit it without a toolchain.
 *
 * Key rules (see evidence-a2.md for the full reasoning):
 * - The key is (ucode_data_hash, modification): one guest shader has several
 *   translations, one per SpirvShaderTranslator::Modification value
 *   (kVersion 12 at generation time; the table carries the version it was
 *   built for and the preload refuses a table built for another version).
 * - The SPIR-V alone is NOT enough to use a shader: the Vulkan command
 *   processor picks pipeline layouts and uploads textures from the shader's
 *   texture/sampler binding lists, which the translator normally fills in
 *   PostTranslation. An entry therefore also carries those lists
 *   (bindings_known == 1, captured at dump time). An entry without bindings
 *   is only installable when the shader provably fetches no textures (the
 *   analyzed ucode has no texture fetches, so the translator would produce
 *   empty lists too); otherwise the install is skipped and the shader is
 *   translated normally. Never install SPIR-V with wrong/empty bindings.
 * - A census-only entry (spirv_word_count == 0) is a placeholder: the hash
 *   is known from the title-screen census (A1-R29) but its SPIR-V has not
 *   been dumped yet. Lookups treat it as a miss.
 * - Entries are sorted by (ucode_data_hash, modification); lookup is a
 *   binary search. Validation is O(n) and runs once (cached inside
 *   ColFindEmbeddedShader); a corrupt table fails open (lookup returns
 *   nullptr, preload logs and startup continues as before).
 */

#include <cstddef>
#include <cstdint>

namespace rex::graphics::vulkan {

// Guest texture-fetch binding, as the translator records it in
// SpirvShader::TextureBinding (see spirv.h). `dimension` is a
// xenos::FetchOpDimension (k1D=0, k2D=1, k3DOrStacked=2, kCube=3); the
// translator normalizes k1D to k2D, so dumped values are 1..3.
struct ColShaderTableTextureBinding {
  uint32_t fetch_constant;  // Guest fetch constant slot [0, 31].
  uint32_t dimension;       // xenos::FetchOpDimension.
  uint32_t is_signed;       // 0 or 1.
};

// Guest sampler binding, as the translator records it in
// SpirvShader::SamplerBinding. Filter values are xenos::TextureFilter
// (kPoint=0, kLinear=1, kBaseMap=2, kUseFetchConst=3) and
// xenos::AnisoFilter (kDisabled=0 .. kMax_16_1=5, kUseFetchConst=7).
struct ColShaderTableSamplerBinding {
  uint32_t fetch_constant;  // Guest fetch constant slot [0, 31].
  uint32_t mag_filter;
  uint32_t min_filter;
  uint32_t mip_filter;
  uint32_t aniso_filter;
};

struct ColShaderTableEntry {
  uint64_t ucode_data_hash;  // XXH3-64 of the guest ucode dwords.
  uint64_t modification;     // SpirvShaderTranslator::Modification::value.
  // xenos::ShaderType: 0 = vertex, 1 = pixel.
  uint32_t shader_type;
  // SPIR-V words as emitted by our translator. 0 (with spirv_words ==
  // nullptr) means census-only: the hash is known, the SPIR-V is not dumped
  // yet. Installers must treat such an entry as a miss.
  uint32_t spirv_word_count;
  const uint32_t* spirv_words;
  // Resource bindings captured at dump time. Meaningful only when
  // bindings_known == 1; otherwise all three fields are zero/null.
  const ColShaderTableTextureBinding* texture_bindings;
  uint32_t texture_binding_count;
  const ColShaderTableSamplerBinding* sampler_bindings;
  uint32_t sampler_binding_count;
  // Bit per fetch constant used by the shader (SpirvShader::used_texture_mask_).
  uint32_t used_texture_mask;
  // 1 = the binding lists above were captured at dump time and are complete.
  // 0 = unknown; installable only if the shader fetches no textures.
  uint32_t bindings_known;
};

struct ColShaderTable {
  uint32_t magic;                 // kColShaderTableMagic ('COLS').
  uint32_t format_version;        // kColShaderTableFormatVersion (1).
  uint32_t modification_version;  // SpirvShaderTranslator::Modification::kVersion
                                  // the table was generated for.
  uint32_t entry_count;
  const ColShaderTableEntry* entries;  // Sorted by (ucode_data_hash, modification).
};

constexpr uint32_t kColShaderTableMagic = 0x534C4F43;  // 'COLS'.
constexpr uint32_t kColShaderTableFormatVersion = 1;
constexpr uint32_t kColShaderTableSpirvMagic = 0x07230203;  // SPIR-V magic.
constexpr uint32_t kColShaderTableShaderTypeVertex = 0;     // xenos::ShaderType::kVertex.
constexpr uint32_t kColShaderTableShaderTypePixel = 1;      // xenos::ShaderType::kPixel.

// The generated table itself (defined in col_shader_table_data.cpp, emitted
// by tools/col_shader_table/generate_col_shader_table.py).
extern const ColShaderTable kColEmbeddedShaderTable;

// Returns the embedded table (never null in a linked build).
const ColShaderTable* ColEmbeddedShaderTable();

// Finds an entry by (ucode_data_hash, modification). Returns nullptr when
// the table is missing/corrupt, there is no such entry, or the entry is
// census-only (no SPIR-V yet). Validates the table once (cached).
const ColShaderTableEntry* ColFindEmbeddedShader(uint64_t ucode_data_hash, uint64_t modification);

// Full structural validation: magic, format version, strictly increasing
// (hash, modification) order, per-entry SPIR-V magic and binding sanity.
// Used by the preload (fail-open) and by the host harness.
bool ColValidateEmbeddedShaderTable(const ColShaderTable* table);

}  // namespace rex::graphics::vulkan
