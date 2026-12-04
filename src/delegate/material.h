#pragma once

#include "delegate/oslShader.h"

#include <pxr/base/gf/vec3f.h>
#include <pxr/imaging/hd/material.h>

#include <map>
#include <memory>
#include <string>

namespace ccl {
class Scene;
class Shader;
class ShaderGraph;
}

PXR_NAMESPACE_OPEN_SCOPE

class HdHouCyclesSession;
struct VolumeSettings;

/// Translates a Hydra material network into a Cycles shader graph. The shader is created once and
/// its graph is replaced on every edit, so prims keep a valid pointer; when the material goes the
/// session deletes the shader once the prims have let go of it.
/// A geometry light's emission added to a material (UsdLuxLightAPI on a prim that has a material): the
/// material's own look plus the light's. For a volume light the emission of the volume shader is scaled by the
/// light's colour and intensity for every ray but the camera's (Karma shows the volume as authored).
struct LightOverlay {
  GfVec3f radiance{0.f};
  bool temperature = false;
  float kelvin = 6500.f;
  bool volume = false;
  bool operator==(LightOverlay const &o) const
  {
    return radiance == o.radiance && temperature == o.temperature && kelvin == o.kelvin && volume == o.volume;
  }
};

class HdHouCyclesMaterial final : public HdMaterial {
 public:
  explicit HdHouCyclesMaterial(SdfPath const &id) : HdMaterial(id) {}

  void Sync(HdSceneDelegate *delegate, HdRenderParam *renderParam, HdDirtyBits *dirtyBits) override;
  void Finalize(HdRenderParam *renderParam) override;
  HdDirtyBits GetInitialDirtyBitsMask() const override { return AllDirty; }

  ccl::Shader *shader() const { return _shader; }
  /// For Volume prims, whose bounding mesh must not show the surface of a material that has both.
  ccl::Shader *volumeShader() const { return _volumeShader ? _volumeShader : _shader; }
  /// True if the network has a volume terminal that was built.
  bool hasVolume() const { return _hasVolume; }

  /// True if the network has a displacement terminal that was built.
  bool hasDisplacement() const { return _hasDisplacement; }
  /// Cycles picks bump mapping, true displacement or both per shader, not per object. A prim that wants another method
  /// than the material's (0 bump, 1 true, 2 both) gets a copy of the shader with that method, so objects sharing a material
  /// can each have their own; the copies are rebuilt with the material. Method 1 is the material's own shader.
  ccl::Shader *shaderForDisplacement(int method, HdHouCyclesSession *session, ccl::Scene *scene);

  /// The shader for an object with its own volume settings (interpolation, sampling, homogeneous, step rate): they are per
  /// shader in Cycles, so objects that share this material and differ get copies; `volumeOnly` picks the volume shader of a
  /// surface-and-volume material (what a Volume prim uses) over the whole one (what a mesh uses).
  ccl::Shader *shaderForVolume(VolumeSettings const &settings, bool volumeOnly, HdHouCyclesSession *session, ccl::Scene *scene);

  /// A copy of the shader (surface, or volume only for a volume light) with the light's emission added, for the prim
  /// `owner`; rebuilt with the material. `releaseLightShader` hands it back.
  ccl::Shader *lightShader(void *owner, LightOverlay const &overlay, HdHouCyclesSession *session, ccl::Scene *scene);
  void releaseLightShader(void *owner, HdHouCyclesSession *session);

  /// Builds the Cycles graph again from the last network (the scene must be locked): the render
  /// vars of the session changed, and every graph ends with their AOV Output nodes.
  void rebuild(HdHouCyclesSession *session, ccl::Scene *scene) { build(session, scene); }

 private:
  void build(HdHouCyclesSession *session, ccl::Scene *scene);

  bool _haveNetwork = false;
  HdMaterialNetwork2 _network;
  oslShader::Sources _oslSources;
  bool _hasVolume = false;
  bool _volumeNeeOnly = false;  // the volume uses kma_volume's modifiers: lit by next event estimation only (core patch 0018)
  bool _hasDisplacement = false;
  std::unique_ptr<ccl::ShaderGraph> variantGraph(HdHouCyclesSession *session);
  std::unique_ptr<ccl::ShaderGraph> volumeVariantGraph(HdHouCyclesSession *session);
  struct Variant {
    ccl::Shader *shader;
    bool volumeOnly;
  };
  std::map<std::string, Variant> _variants;  // displacement method / volume settings -> copy of the shader
  struct LightCopy {
    ccl::Shader *shader;
    LightOverlay overlay;
  };
  std::map<void *, LightCopy> _lightCopies;  // geometry light -> copy of the shader with its emission
  std::unique_ptr<ccl::ShaderGraph> lightGraph(HdHouCyclesSession *session, LightOverlay const &overlay);
  ccl::Shader *_shader = nullptr;
  ccl::Shader *_volumeShader = nullptr;
};

PXR_NAMESPACE_CLOSE_SCOPE
