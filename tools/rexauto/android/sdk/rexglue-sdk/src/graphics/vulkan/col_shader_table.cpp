/**
 * Ronda 29, T1: embedded known-shader table — lookup and validation.
 * Own code; no code copied from ALMR-Liddell or any other port.
 */

#include <rex/graphics/vulkan/col_shader_table.h>

namespace rex::graphics::vulkan {

const ColShaderTable* ColEmbeddedShaderTable() { return &kColEmbeddedShaderTable; }

bool ColValidateEmbeddedShaderTable(const ColShaderTable* table) {
  if (table == nullptr) {
    return false;
  }
  if (table->magic != kColShaderTableMagic) {
    return false;
  }
  if (table->format_version != kColShaderTableFormatVersion) {
    return false;
  }
  if (table->entry_count == 0) {
    return table->entries == nullptr;
  }
  if (table->entries == nullptr) {
    return false;
  }
  for (uint32_t i = 0; i < table->entry_count; ++i) {
    const ColShaderTableEntry& entry = table->entries[i];
    if (i > 0) {
      const ColShaderTableEntry& previous = table->entries[i - 1];
      if (entry.ucode_data_hash < previous.ucode_data_hash ||
          (entry.ucode_data_hash == previous.ucode_data_hash &&
           entry.modification <= previous.modification)) {
        // Entries must be strictly increasing in (hash, modification):
        // the binary search below depends on it, and a duplicate key would
        // make two different SPIR-V blobs claim the same shader.
        return false;
      }
    }
    if (entry.shader_type > kColShaderTableShaderTypePixel) {
      return false;
    }
    if (entry.spirv_word_count == 0) {
      // Census-only entry: no SPIR-V yet. The pointer must be null so no
      // reader can mistake an empty entry for a zero-length module.
      if (entry.spirv_words != nullptr) {
        return false;
      }
    } else {
      if (entry.spirv_words == nullptr || entry.spirv_word_count < 5 ||
          entry.spirv_words[0] != kColShaderTableSpirvMagic) {
        return false;
      }
    }
    if (entry.bindings_known) {
      if ((entry.texture_binding_count == 0) != (entry.texture_bindings == nullptr)) {
        return false;
      }
      if ((entry.sampler_binding_count == 0) != (entry.sampler_bindings == nullptr)) {
        return false;
      }
      for (uint32_t j = 0; j < entry.texture_binding_count; ++j) {
        const ColShaderTableTextureBinding& binding = entry.texture_bindings[j];
        if (binding.fetch_constant >= 32 || binding.dimension > 3 || binding.is_signed > 1) {
          return false;
        }
      }
      for (uint32_t j = 0; j < entry.sampler_binding_count; ++j) {
        const ColShaderTableSamplerBinding& binding = entry.sampler_bindings[j];
        if (binding.fetch_constant >= 32 || binding.mag_filter > 3 || binding.min_filter > 3 ||
            binding.mip_filter > 3 || binding.aniso_filter > 7) {
          return false;
        }
      }
    } else {
      // Unknown bindings: every binding field must be zero/null, so a reader
      // can never use a half-known list.
      if (entry.texture_bindings != nullptr || entry.texture_binding_count != 0 ||
          entry.sampler_bindings != nullptr || entry.sampler_binding_count != 0 ||
          entry.used_texture_mask != 0) {
        return false;
      }
    }
  }
  return true;
}

const ColShaderTableEntry* ColFindEmbeddedShader(uint64_t ucode_data_hash, uint64_t modification) {
  const ColShaderTable* table = ColEmbeddedShaderTable();
  // Validation is O(n); run it once per process. A table that fails it is
  // treated as absent (fail-open): every lookup misses and the game
  // translates shaders normally.
  static const bool table_valid = ColValidateEmbeddedShaderTable(table);
  if (!table_valid) {
    return nullptr;
  }
  size_t low = 0;
  size_t high = table->entry_count;
  while (low < high) {
    const size_t middle = low + (high - low) / 2;
    const ColShaderTableEntry& entry = table->entries[middle];
    if (entry.ucode_data_hash < ucode_data_hash ||
        (entry.ucode_data_hash == ucode_data_hash && entry.modification < modification)) {
      low = middle + 1;
    } else {
      high = middle;
    }
  }
  if (low >= table->entry_count) {
    return nullptr;
  }
  const ColShaderTableEntry& entry = table->entries[low];
  if (entry.ucode_data_hash != ucode_data_hash || entry.modification != modification) {
    return nullptr;
  }
  if (entry.spirv_word_count == 0 || entry.spirv_words == nullptr) {
    // Census-only entry: the hash is known but the SPIR-V has not been
    // dumped yet. A miss, not an installable shader.
    return nullptr;
  }
  return &entry;
}

}  // namespace rex::graphics::vulkan
