/**
 ******************************************************************************
 * Xenia : Xbox 360 Emulator Research Project                                 *
 ******************************************************************************
 * Copyright 2022 Ben Vanik. All rights reserved.                             *
 * Released under the BSD license - see LICENSE in the root for more details. *
 ******************************************************************************
 *
 * @modified    Tom Clay, 2026 - Adapted for ReXGlue runtime
 */

#include <cstring>
#include <utility>
#include <vector>

#include <rex/graphics/pipeline/shader/spirv.h>

namespace rex::graphics {

SpirvShader::SpirvShader(xenos::ShaderType shader_type, uint64_t ucode_data_hash,
                         const uint32_t* ucode_dwords, size_t ucode_dword_count,
                         std::endian ucode_source_endian)
    : Shader(shader_type, ucode_data_hash, ucode_dwords, ucode_dword_count, ucode_source_endian) {}

bool SpirvShader::SetPretranslatedBindings(std::vector<TextureBinding> texture_bindings,
                                           std::vector<SamplerBinding> sampler_bindings,
                                           uint32_t used_texture_mask) {
  if (bindings_setup_entered_.test_and_set(std::memory_order_relaxed)) {
    // Already set up by a real translation of some modification: those
    // bindings are the correct ones (they came from the translator). Accept
    // the table's only when identical; otherwise the table is stale for
    // this shader and the caller must translate normally. Compared field by
    // field (not memcmp: the bitfield structs may carry padding bits).
    if (texture_bindings_.size() != texture_bindings.size() ||
        sampler_bindings_.size() != sampler_bindings.size() ||
        used_texture_mask_ != used_texture_mask) {
      return false;
    }
    for (size_t i = 0; i < texture_bindings_.size(); ++i) {
      if (texture_bindings_[i].fetch_constant != texture_bindings[i].fetch_constant ||
          texture_bindings_[i].dimension != texture_bindings[i].dimension ||
          texture_bindings_[i].is_signed != texture_bindings[i].is_signed) {
        return false;
      }
    }
    for (size_t i = 0; i < sampler_bindings_.size(); ++i) {
      if (sampler_bindings_[i].fetch_constant != sampler_bindings[i].fetch_constant ||
          sampler_bindings_[i].mag_filter != sampler_bindings[i].mag_filter ||
          sampler_bindings_[i].min_filter != sampler_bindings[i].min_filter ||
          sampler_bindings_[i].mip_filter != sampler_bindings[i].mip_filter ||
          sampler_bindings_[i].aniso_filter != sampler_bindings[i].aniso_filter) {
        return false;
      }
    }
    return true;
  }
  texture_bindings_ = std::move(texture_bindings);
  sampler_bindings_ = std::move(sampler_bindings);
  used_texture_mask_ = used_texture_mask;
  return true;
}

Shader::Translation* SpirvShader::CreateTranslationInstance(uint64_t modification) {
  return new SpirvTranslation(*this, modification);
}

}  // namespace rex::graphics
